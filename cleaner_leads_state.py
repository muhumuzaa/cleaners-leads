
"""Send one simulated SMS and save its Foundry"""

import argparse
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool, PromptAgentDefinition
from azure.core import MatchConditions
from azure.core.exceptions import ResourceModifiedError
from azure.data.tables import TableClient 
from azure.identity import AzureCliCredential


from cleaner_leads_tool import reply

AGENT_NAME = "cleaners_leads_state-lab"
PARTITION_KEY ="MapleShine"
TABLE_ENDPOINT = "https://cleanerstorage.table.core.windows.net/"


def setup_agent(project):
    #Register the same tool contract used by the local reply() function
    tool = FunctionTool(
        name = "check_availability",
        description= "Check the fictional Toronto Cleaning calendar.",
        parameters= {
            "type": "object",
            "properties": {
                "service": {
                    "type": "string",
                    "description": "Use 'move-out clean' for move-out cleaning.",
                },
                "neighborhood": {"type": "string" },
                "date":{"type": "string", "description": "Date in YYYY-MM-DD format."}, 
                "earliest_time": {
                    "type": "string",
                    "description": "Optional earliest local time in HH:MM format",
                },

            },
            "required": ["service", "neighborhood", "date"],
            "additionalProperties": False
        },

        strict=False,
    )
    agent = project.agents.create_version(
        agent_name=AGENT_NAME,
        definition=PromptAgentDefinition(
            model=os.environ["FOUNNRY_MODEL_DEPLOYMENT"],
            instructions=(
                "This is a fictional calendar exercise for Maple Shine Cleaning. "
                "Collect cleaning type, neighbourhood, and requested date. "
                "Use earlier conversation details and ask one question for any missing detail. "
                "Once all three are known, call check_availability. Pass the earliest time "
                "if supplied. Offer only returned slots, in Toronto time. "
                "If there are no slots, ask for another day. Keep replies short. Never book."
            ),
            tools =[tool]
        )
    )
    print(f"Saved agent {agent.name}, version {agent.version}.")


def get_conversation_id(table, client, lead):
    # A subsequent process reads this ID from Azure and resules the same conversation.

    if lead.get("FoundryConversationId"):
        print("Resuming the saved conversation.")
        return lead["FoundryConversationId"]

    #Save the ID before sending the first message. Merge changes only this propery
    conversation = client.conversations.create()
    keys = {"PartitionKey": lead["PartitionKey"], "RowKey": lead["RowKey"]}
