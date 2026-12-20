#!/usr/bin/python3
import os
import datetime
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

slack_token = os.environ.get("SLACK_API_TOKEN", "")
slack_client = WebClient(token=slack_token)
slack_channel = 'C06MVFGT83A'

def send(server, data):
    try:
        text = ''
        slack_channel = 'C06MVFGT83A' if server == 'live' else 'C08M5CQ28VB'

        if data['type'] == 'push':
            time_str = ''
            user_names = ''
            if data['time_str'] != '':
                time_str = f" - {data['time_str']}"
            if len(data['user_names']) > 0:
                user_names = f"({', '.join(data['user_names'])})"

            text = f"[{server}] {data['time']} {data['msg']}{time_str} {user_names}"
        elif data['type'] == 'sms':
            text = f"[{server}] {data['time']} {data['msg']}"
        response = slack_client.chat_postMessage(
            channel=slack_channel,
            text=text
        )
    except SlackApiError as e:
        assert e.response["error"]

def error(server, msg):
    try:
        slack_channel = 'C06MVFGT83A' if server == 'live' else 'C08M5CQ28VB'

        text = f"[{server}] {datetime.datetime.now().strftime('%H:%M')} {msg}"
        response = slack_client.chat_postMessage(
            channel=slack_channel,
            text=text
        )
    except SlackApiError as e:
        assert e.response["error"]

