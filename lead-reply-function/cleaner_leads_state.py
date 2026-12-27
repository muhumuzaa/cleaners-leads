"""Send one simulated SMS and save its Foundry conversation on the matched lead."""

import argparse
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool, PromptAgentDefinition
from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError
from azure.data.tables import TableClient, UpdateMode
from azure.identity import AzureCliCredential

from cleaner_leads_tool import reply


AGENT_NAME = "cleaners-leads-state-lab"
PARTITION_KEY = "MapleShine"
TABLE_ENDPOINT = "https://cleanerstorage.table.core.windows.net/"

def setup_agent(project):
    # Register the same tool contract used by the local reply() function.
    tool = FunctionTool(
        name="check_availability",
        description="Check the fictional Toronto cleaning calendar.",
        parameters={
            "type": "object",
            "properties": {
                "service": {
                    "type": "string",
                    "description": "Use 'move-out clean' for move-out cleaning.",
                },
                "neighborhood": {"type": "string"},
                "date": {"type": "string", "description": "Date in YYYY-MM-DD format."},
                "earliest_time": {
                    "type": "string",
                    "description": "Optional earliest local time in HH:MM format.",
                },
            },
            "required": ["service", "neighborhood", "date"],
            "additionalProperties": False,
        },
        strict=False,
    )

    agent = project.agents.create_version(
        agent_name=AGENT_NAME,
        definition=PromptAgentDefinition(
            model=os.environ["FOUNDRY_MODEL_DEPLOYMENT"],
            instructions=(
                "This is a fictional calendar exercise for Maple Shine Cleaning. "
                "Collect cleaning type, neighbourhood, and requested date. "
                "Use earlier conversation details and ask one question for any missing detail. "
                "Once all three are known, call check_availability. Pass the earliest time "
                "if supplied. Offer only returned slots, in Toronto time. "
                "If there are no slots, ask for another day. Keep replies short. Never book."
            ),
            tools=[tool],
        ),
    )
    print(f"Saved agent {agent.name}, version {agent.version}.")


def match_reply(message_id, caller, message):
    # Reuse the incoming-reply Logic App to find the unique lead for this SMS.
    payload = {"MessageSid": message_id, "From": caller, "Body": message}
    request = Request(
        os.environ["LECKART_REPLY_URL"],
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise SystemExit(f"Reply workflow returned HTTP {error.code}: {error.read().decode('utf-8', 'replace')}")


def get_conversation_id(table, client, lead):
    # A subsequent process reads this ID from Azure and resumes the same conversation.
    if lead.get("FoundryConversationId"):
        print("Resuming the saved conversation.")
        return lead["FoundryConversationId"]

    # Save the ID before sending the first message. Merge changes only this property.
    conversation = client.conversations.create()
    keys = {"PartitionKey": lead["PartitionKey"], "RowKey": lead["RowKey"]}
    try:
        table.update_entity(
            {**keys, "FoundryConversationId": conversation.id},
            mode=UpdateMode.MERGE,
            etag=lead.metadata["etag"],
            match_condition=MatchConditions.IfNotModified,
        )
    except ResourceModifiedError:
        # If another run saved an ID first, use its conversation instead.
        client.conversations.delete(conversation_id=conversation.id)
        latest = table.get_entity(lead["PartitionKey"], lead["RowKey"])
        if latest.get("FoundryConversationId"):
            print("Resuming the conversation saved by the other run.")
            return latest["FoundryConversationId"]
        raise SystemExit("The lead changed during setup. Run the lab command again.")

    print("Created and saved a new conversation.")
    return conversation.id

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="Register the reusable lab agent.")
    parser.add_argument("--message-id", help="ID for the simulated incoming SMS.")
    parser.add_argument("message", nargs="?", help="One customer text to process.")
    args = parser.parse_args()
    if not args.setup and (not args.message_id or not args.message):
        parser.error("Provide --message-id and one message, or use --setup.")

    credential = AzureCliCredential()
    with AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=credential) as project:
        if args.setup:
            setup_agent(project)
            return

        caller = os.environ["LECKART_TEST_CALLER"]
        matched = match_reply(args.message_id, caller, args.message)
        with TableClient(TABLE_ENDPOINT, table_name="Leads", credential=credential) as table:
            lead = table.get_entity(PARTITION_KEY, matched["leadId"])
            if lead.get("Caller") != caller:
                raise SystemExit("The matched lead has a different caller number.")
            with project.get_openai_client(agent_name=AGENT_NAME) as client:
                conversation_id = get_conversation_id(table, client, lead)
                print(f"Matched lead: {lead['RowKey']}")
                print(f"Conversation ID: {conversation_id}")
                print(f"Agent: {reply(client, conversation_id, matched['message'], no_slots=False)}")


if __name__ == "__main__":
    main()
