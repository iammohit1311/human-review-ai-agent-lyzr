"""Integration layer for external services like Slack and Gmail."""

import asyncio
import json
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Optional
from uuid import UUID

import aiohttp
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from slack_sdk.web.async_client import AsyncWebClient

from config import settings
from models import ApprovalRequest, ChannelType, ApprovalStatus
from approval_engine import ApprovalEngine


class SlackIntegration:
    """Slack integration for approval notifications."""
    
    def __init__(self):
        self.client = AsyncWebClient(token=settings.slack_bot_token)
        self.signing_secret = settings.slack_signing_secret
    
    async def send_approval_request(
        self, 
        approval_request: ApprovalRequest, 
        channel_id: str
    ) -> bool:
        """Send approval request to Slack channel."""
        try:
            approval_engine = ApprovalEngine(None)  # We'll pass db when needed
            message_data = approval_engine.generate_slack_message(approval_request)
            
            response = await self.client.chat_postMessage(
                channel=channel_id,
                blocks=message_data["blocks"],
                text=message_data["text"]
            )
            
            return response["ok"]
        except Exception as e:
            print(f"Error sending Slack message: {e}")
            return False
    
    async def handle_slack_interaction(self, payload: Dict[str, Any]) -> bool:
        """Handle Slack button interactions."""
        try:
            # Parse the payload
            if payload.get("type") == "block_actions":
                actions = payload.get("actions", [])
                for action in actions:
                    if action.get("type") == "button":
                        approval_request_id = UUID(action.get("value"))
                        action_id = action.get("action_id")
                        
                        # Determine approval status
                        if action_id == "approve":
                            status = ApprovalStatus.APPROVED
                        elif action_id == "reject":
                            status = ApprovalStatus.REJECTED
                        else:
                            continue
                        
                        # Get user info
                        user_id = payload.get("user", {}).get("id")
                        user_info = await self.client.users_info(user=user_id)
                        user_name = user_info.get("user", {}).get("real_name", "Unknown")
                        
                        # Process the approval response
                        response_data = {
                            "decision": "approve" if status == ApprovalStatus.APPROVED else "reject",
                            "channel": "slack",
                            "user_id": user_id,
                            "user_name": user_name
                        }
                        
                        # Update the message to show the response
                        await self.client.chat_update(
                            channel=payload.get("channel", {}).get("id"),
                            ts=payload.get("message", {}).get("ts"),
                            text=f"✅ Decision made by {user_name}: {status.value}",
                            blocks=[]
                        )
                        
                        return True
            
            return False
        except Exception as e:
            print(f"Error handling Slack interaction: {e}")
            return False


class GmailIntegration:
    """Gmail integration for approval notifications."""
    
    def __init__(self):
        self.service = None
        self.credentials_file = settings.gmail_credentials_file
        self.token_file = settings.gmail_token_file
        self.scopes = ['https://www.googleapis.com/auth/gmail.send']
    
    def _get_credentials(self) -> Credentials:
        """Get Gmail API credentials."""
        creds = None
        
        # Load existing token
        try:
            creds = Credentials.from_authorized_user_file(self.token_file, self.scopes)
        except FileNotFoundError:
            pass
        
        # If no valid credentials, get new ones
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_file, self.scopes
                )
                creds = flow.run_local_server(port=0)
            
            # Save credentials for next run
            with open(self.token_file, 'w') as token:
                token.write(creds.to_json())
        
        return creds
    
    async def send_approval_request(
        self, 
        approval_request: ApprovalRequest, 
        email_address: str
    ) -> bool:
        """Send approval request via Gmail."""
        try:
            if not self.service:
                creds = self._get_credentials()
                self.service = build('gmail', 'v1', credentials=creds)
            
            approval_engine = ApprovalEngine(None)
            html_content = approval_engine.generate_email_template(approval_request)
            
            # Create email message
            message = MIMEMultipart('alternative')
            message['to'] = email_address
            message['from'] = 'noreply@human-in-loop.com'
            message['subject'] = f"Approval Required: {approval_request.title}"
            
            # Add HTML content
            html_part = MIMEText(html_content, 'html')
            message.attach(html_part)
            
            # Send email
            raw_message = {
                'raw': message.as_string().encode('utf-8').decode('utf-8')
            }
            
            result = self.service.users().messages().send(
                userId='me', body=raw_message
            ).execute()
            
            return result.get('id') is not None
            
        except Exception as e:
            print(f"Error sending Gmail: {e}")
            return False
    
    async def send_simple_email(
        self, 
        to_email: str, 
        subject: str, 
        html_content: str
    ) -> bool:
        """Send a simple email via Gmail."""
        try:
            if not self.service:
                creds = self._get_credentials()
                self.service = build('gmail', 'v1', credentials=creds)
            
            message = MIMEMultipart('alternative')
            message['to'] = to_email
            message['from'] = 'noreply@human-in-loop.com'
            message['subject'] = subject
            
            html_part = MIMEText(html_content, 'html')
            message.attach(html_part)
            
            raw_message = {
                'raw': message.as_string().encode('utf-8').decode('utf-8')
            }
            
            result = self.service.users().messages().send(
                userId='me', body=raw_message
            ).execute()
            
            return result.get('id') is not None
            
        except Exception as e:
            print(f"Error sending simple email: {e}")
            return False


class IntegrationManager:
    """Manages all external integrations."""
    
    def __init__(self):
        self.slack = SlackIntegration() if settings.slack_bot_token else None
        self.gmail = GmailIntegration()
    
    async def send_approval_request(
        self, 
        approval_request: ApprovalRequest
    ) -> bool:
        """Send approval request through the appropriate channel."""
        try:
            if approval_request.channel == ChannelType.SLACK and self.slack:
                return await self.slack.send_approval_request(
                    approval_request, 
                    approval_request.channel_id
                )
            elif approval_request.channel == ChannelType.EMAIL and self.gmail:
                return await self.gmail.send_approval_request(
                    approval_request, 
                    approval_request.channel_id
                )
            else:
                # For web channel, we don't send external notifications
                return True
                
        except Exception as e:
            print(f"Error sending approval request: {e}")
            return False
    
    async def handle_external_response(
        self, 
        channel: ChannelType, 
        payload: Dict[str, Any]
    ) -> bool:
        """Handle responses from external channels."""
        try:
            if channel == ChannelType.SLACK and self.slack:
                return await self.slack.handle_slack_interaction(payload)
            else:
                return False
                
        except Exception as e:
            print(f"Error handling external response: {e}")
            return False
    
    async def send_notification(
        self, 
        channel: ChannelType, 
        channel_id: str, 
        subject: str, 
        message: str
    ) -> bool:
        """Send a general notification through the specified channel."""
        try:
            if channel == ChannelType.EMAIL and self.gmail:
                html_content = f"""
                <html>
                <body>
                    <h2>{subject}</h2>
                    <p>{message}</p>
                </body>
                </html>
                """
                return await self.gmail.send_simple_email(channel_id, subject, html_content)
            else:
                return False
                
        except Exception as e:
            print(f"Error sending notification: {e}")
            return False


# Global integration manager
integration_manager = IntegrationManager()
