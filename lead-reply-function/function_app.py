import azure.functions as func
import datetime
import json
import os
import logging

from azure.ai.projects import AIProjectClient
from azure.data.tables import TableClient
from azure.identity import AzureCliCredential, ManagedIdentityCredential

from cleaner_leads_state import AGENT_NAME, PARTITION_KEY, TABLE_ENDPOINT
from cleaner_leads_state import get_conversation_id
from cleaner_leads_state import reply

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="lead-reply", methods=["POST"])
def lead_reply(req: func.HttpRequest) -> func.HttpResponse:
    try:
        payload = req.get_json()
        lead_id = payload["leadId"]
        message = payload["message"]
        if not isinstance(lead_id, str) or not lead_id.strip():
            raise ValueError("leadId must be a nonempty string")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be nonempty string.")
    except (ValueError, KeyError, TypeError):
        return func.HttpResponse("Provide leadId and message in JSON.", status_code=400)

    #Use the same Azure CLI account as the working local lab.
    if os.getenv("WEBSITE_SITE_NAME"):
        credential = ManagedIdentityCredential()
    else:
        credential = AzureCliCredential()
        
    with TableClient(TABLE_ENDPOINT, table_name="Leads", credential=credential) as table:
        lead = table.get_entity(PARTITION_KEY, lead_id)
        with AIProjectClient(
            endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
            credential=credential,
        ) as project:
            with project.get_openai_client(agent_name=AGENT_NAME) as client:
                conversation_id = get_conversation_id(table, client, lead)
                answer = reply(client, conversation_id, message, no_slots=False)

    return func.HttpResponse(
        json.dumps({"leadId": lead_id, "reply": answer}),
        mimetype="application/json"
    )

