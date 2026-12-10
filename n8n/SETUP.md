# Missed-call WhatsApp agent on n8n (free hosting)

```
Customer calls business ──(no answer, forwarded)──> Twilio number
  └─ n8n "Missed call" workflow: rings owner 20s ──missed──> WhatsApp opener template (Meta)
Customer replies on WhatsApp ──> Meta webhook ──> n8n "Booking agent" workflow
  └─ Claude + memory + tools (Google Calendar, owner alert) ──> WhatsApp reply
```

## 1. Free server: Oracle Cloud Always Free
1. Sign up at oracle.com/cloud/free (needs a card for identity, Always Free resources are not charged).
2. Create a Compute instance: image Ubuntu 24.04, shape `VM.Standard.A1.Flex` (1 OCPU, 6 GB is plenty) or `VM.Standard.E2.1.Micro`. Download the SSH key.
3. In the instance's VCN → Security List, add ingress rules for TCP 80 and 443 from 0.0.0.0/0.
4. SSH in and open the firewall plus install Docker:
   ```bash
   sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT && sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT && sudo netfilter-persistent save
   curl -fsSL https://get.docker.com | sudo sh
   ```
5. Free domain with HTTPS: use `<your-ip-with-dashes>.sslip.io` (e.g. `129-1-2-3.sslip.io`), no signup needed. Or a free DuckDNS name.

## 2. Run n8n with automatic HTTPS
On the server, make `~/n8n/docker-compose.yml`:
```yaml
services:
  n8n:
    image: docker.n8n.io/n8nio/n8n:latest
    restart: always
    environment:
      - N8N_HOST=YOUR_DOMAIN
      - N8N_PROTOCOL=https
      - WEBHOOK_URL=https://YOUR_DOMAIN/
      - GENERIC_TIMEZONE=Europe/Istanbul
      - N8N_RUNNERS_ENABLED=true
    volumes:
      - n8n_data:/home/node/.n8n
  caddy:
    image: caddy:2
    restart: always
    ports: ["80:80", "443:443"]
    command: caddy reverse-proxy --from YOUR_DOMAIN --to n8n:5678
    volumes:
      - caddy_data:/data
volumes:
  n8n_data:
  caddy_data:
```
Then `cd ~/n8n && sudo docker compose up -d`, open `https://YOUR_DOMAIN`, create your owner account.

## 3. Meta WhatsApp Cloud API (no Twilio markup)
1. developers.facebook.com → Create app → Business → add **WhatsApp**.
2. Add the client's phone number (it must receive a verification SMS or voice call) and note the **Phone number ID**.
3. Create a **System User** in Business Settings with a permanent access token (`whatsapp_business_messaging` permission).
4. Templates (WhatsApp Manager → Message templates), category **Utility**:
   - `missed_call_opener`: `Sorry we missed your call at {{1}}. What can we help you with?`
   - `owner_alert`: `Booking assistant update: {{1}}`
5. Webhook: Callback URL `https://YOUR_DOMAIN/webhook/whatsapp-<webhook_secret>`, Verify token = `wa_verify_token`. Subscribe to the **messages** field. (Activate workflow 2 first so the verify call succeeds.)

## 4. Twilio voice number (catches missed calls)
1. Buy a voice number in the client's country.
2. Number → Voice → "A call comes in" → Webhook POST `https://YOUR_DOMAIN/webhook/missed-call-voice-<webhook_secret>`.
3. The business sets **conditional call forwarding** (busy / no answer) from their line to this number. Most carriers: `**61*<number>#` and `**67*<number>#`.

## 5. Build and import the workflows for a client
On your laptop:
```bash
cp client.example.json clients/<slug>.json   # fill it in
python3 build.py clients/<slug>.json ../system_prompt.md out
```
In n8n: Workflows → Import from file → pick both JSON files. Then set credentials once:
- **Header Auth** credential named "Meta WhatsApp": name `Authorization`, value `Bearer <system user token>`. Select it in: Send WhatsApp opener, Send reply, escalate.
- **Anthropic** credential (API key) on the Claude node.
- **Google Calendar OAuth2** on get_booked_times and book_appointment (connect the client's calendar).
Activate both workflows.

## 6. Test before you show anyone
1. Call the Twilio number, don't answer the owner phone. You should get the WhatsApp opener within seconds.
2. Reply "my tooth has been hurting" and book a slot. Check the event appears in Google Calendar and the owner gets the alert.
3. Try: "is this a bot", a Saturday request, "my face is swollen" (must escalate), "stop".
4. Check n8n → Executions for any red node.

## Known limits of version 1
- Chat memory lives in n8n's memory and resets when n8n restarts. Fine for short booking chats; swap the memory node for Postgres Chat Memory later if needed.
- Webhooks are protected only by the secret in the URL. Keep `webhook_secret` long and private.
- Calendar slots are worked out by Claude from booked events. Spot-check the first bookings.
- One pair of workflows per client. Clone and re-import for each new client.
