# Appointment reminder add-on

Every day at 10:00 (client timezone) n8n reads tomorrow's Google Calendar events, finds the phone in the
description (`Phone: +90...`, the booking agent writes this), and sends a WhatsApp template. Each event is
reminded once. Replies land in the booking agent, which handles "change" or "cancel".

## 1. Create the template in Meta (WhatsApp Manager → Message templates → Create)
- Name: `appointment_reminder`  ·  Category: **Utility**  ·  Language: English
- Body:
  ```
  Hi, a reminder of your appointment at {{1}} on {{2}}. Reply here if you need to change it.
  ```
- Samples: `{{1}}` = Bayfront Dental, `{{2}}` = Tuesday 10:30 AM. Submit. Approval is usually minutes.

## 2. In n8n, workflow "Bayfront Dental | Appointment reminder"
- **Tomorrow's appointments**: pick a Google Calendar OAuth2 credential.
- **Send reminder**: pick the same Header Auth "Meta WhatsApp" credential.
- Publish.

## 3. Test
Add a calendar event for tomorrow with description `Phone: +15551234567`, open the workflow, click
**Execute workflow**. The WhatsApp reminder should arrive.

## Config (optional, in clients/<slug>.json)
```json
"addons": {"reminder": {"enabled": true, "send_hour": 10, "template": "appointment_reminder"}}
```
