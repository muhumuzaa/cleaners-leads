
import argparse
import json
import os
from datetime import time


def check_availability(service, neighborhood, date, earliest_time = None, *, no_slots =False):
    # Return matching slots from calendar
    #This is the mock calendar. one move-out slot in North York
    matches = (
        service.strip().casefold() == "move-out clean"
        and neighborhood.strip().casefold() == "north york"
        and date == "2026-12-11"
    )

    #if customer asks for a time window, check whether 3pm fits it.
    if earliest_time is not None:
        try:
            matches = matches and time.fromisoformat(earliest_time) <= time(15, 0)
        except (TypeError, ValueError):
            return {"error": "earliest_time must be a local time in HH:MM format"}
    # -- no slots makes it possible to test agent's response to empty calendar
    return{
        "slots": ["2026-12-11T15:00:00-05:00"] if matches and not no_slots else [],
        "timezone": "America/Toronto",
    }


def reply(client, conversation_id, message, no_slots):
    response = client.responses.create(
        input=message,
        conversation=conversation_id,
    )

    for tool_round in range(5):
        if response.status != "completed":
            raise RuntimeError(f"Foundry response status: {response.status}")

        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            return response.output_text

        if tool_round == 4:
            break

        outputs = []
        for call in calls:
            if call.name != "check_availability":
                raise RuntimeError(f"Unexpected tool: {call.name}")

            arguments = json.loads(call.arguments)
            print(f"Tool requested: {call.name} {arguments}")

            result = check_availability(**arguments, no_slots=no_slots)
            print(f"Tool result: {result}")
            outputs.append({
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": json.dumps(result),
            })

        # Send the collected results, then inspect Foundry's next reply.
        response = client.responses.create(
            input=outputs,
            conversation=conversation_id,
        )

    # This runs only if the outer loop exits without a final text reply.
    raise RuntimeError("The agent exceeded the lab's tool-call limit.")
    #Send simulated sms to Foundry
    response = client.responses.create(input=message, conversation=conversation_id)

    #give agent limited time to request the tool
    for tool_round in range(5):
        if response.status != "completed":
            raise RuntimeError(f"Foundry response status: {response.status}")
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            #normal text reply might ask for missing details or offer time
            return response.output_text

        if tool_round == 4:
            break

        outputs = []
        for call in calls:
            if call.name != "check_availability":
                raise RuntimeError(f"Unexpected tool: {call.name}")
            arguments = json.loads(call.arguments)

            #Foundry supplies the arguments. Python checks the mock calendar
            arguments = json.loads(call.arguments)


            print(f"Tool requested: {call.name} {arguments}")

            #Foundry chooses the tool and its arguments. Python runs it locally
            result = check_availability(**arguments, no_slots=no_slots)
            print(f"Tool result: {result}")
            outputs.append({
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": json.dumps(result),
            })

            #The call ID pairs each tool result with the agent's original request
            response = client.responses.create(input=outputs, conversation =conversation_id)
            raise RuntimeError("The agent exceeded the lab's tool-call limit.")

def main():
    from azure.ai.projects import AIProjectClient
    from azure.ai.projects.models import FunctionTool, PromptAgentDefinition
    from azure.identity import AzureCliCredential

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-slots", action="store_true", help="Return an empty calendar." )
    args = parser.parse_args()

    #Read the project URL and deployed model name from the terminal environment.
    endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT")
    model = os.environ.get("FOUNDRY_MODEL_DEPLOYMENT")
    if not endpoint or not model:
        parser.error("Set endpoint and model first")

    #This schema tells foundry what the tool does and which inputs it accepts
    tool = FunctionTool(
        name ="check_availability",
        description ="Read fictional cleaning availability in Toronto after collection the required details.",
        parameters={
    "type": "object",
    "properties": {
        "service": {
            "type": "string",
            "description": "Use 'move-out clean' for move-out cleaning.",
        },
        "neighborhood": {
            "type": "string",
        },
        "date": {
            "type": "string",
            "description": "Requested date in YYYY-MM-DD format.",
        },
        "earliest_time": {
            "type": "string",
            "description": "Optional earliest local time in HH:MM format.",
        },
    },
    "required": ["service", "neighborhood", "date"],
    "additionalProperties": False,
},
        strict = False,
    )

    #These rules govern the agent's conversation and when it shouls ask for the tool.
    instructions =(
        "Qualify cleaning leads for Maple Shine Cleaning. Collect service, neighbourhood, "
        "and requested date. Ask one short question for a missing required detail before "
        "using a tool. When all three are known, call check_availability. Pass the customer's "
        "earliest time if supplied. Offer only returned slots in Toronto local time. If no "
        "slots match, ask for another day. Keep replies suitable for SMS. Never book a job."
    )


    #Reuse the Azure account you signed into with 'az login'
    with AIProjectClient(endpoint=endpoint, credential = AzureCliCredential()) as project:
        #Register a temporary version of the names agent for this lab run
        agent = project.agents.create_version(
            agent_name = "cleaners-leads-agent",
            definition =PromptAgentDefinition(model=model, instructions=instructions, tools=[tool]),
        )
        try:
            with project.get_openai_client(agent_name = agent.name) as client:
                conversation = client.conversations.create()
                try:
                    #Both runs share one conversation ID so the second can refer to the first
                    messages = [
                        "I need a move out clean on Friday, December 11, 2026.",
                        "North York, after 2 pm."
                    ]
                    for message in messages:
                        print(f"\nCustomer: {message}")
                        print(f"Agent: {reply(client, conversation.id, message, args.no_slots)}")
                finally:
                    client.conversations.delete(conversation_id = conversation.id)
        finally:
            #Clean up agent version created by this run, even if step fails
            project.agents.delete_version(agent_name=agent.name, agent_version=agent.version)

if __name__=="__main__":
    main()
