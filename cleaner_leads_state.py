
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

    )