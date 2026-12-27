import azure.functions as func
import datetime
import json
import logging

from azure.ai.projects import AIProjectClient
from azure.data.tables import TableClient
from azure.identity import AzureCliCredential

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
    credential = AzureCliCredential()
    with TableClient(TABLE_ENDPOINT, table_name="Leads", credential=credential) as table:
        
