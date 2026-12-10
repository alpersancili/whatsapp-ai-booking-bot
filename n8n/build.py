"""Build the two n8n workflows for one client.

Usage: python3 build.py client.json ../system_prompt.md out_dir
Writes <slug>-missed-call.json and <slug>-whatsapp-agent.json, ready to import into n8n.
"""
import json, sys, uuid, pathlib

cfg = json.loads(pathlib.Path(sys.argv[1]).read_text())
prompt = pathlib.Path(sys.argv[2]).read_text()
out = pathlib.Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
S = cfg["webhook_secret"]
GRAPH = "https://graph.facebook.com/v21.0/" + cfg["wa_phone_number_id"] + "/messages"

TOOLS_NOTE = """

## Tools in this system
- get_booked_times: returns events already booked between two times. Free slots are times inside business hours, on the hour or half hour, {{slot_minutes}} minutes long, that do not overlap any returned event and are not in the past. Check a range of 2 to 3 business days.
- book_appointment: creates the booking. Pass start and end as ISO 8601 with the UTC offset {{utc_offset}}.
- escalate: sends a short alert to the business owner. Also call it after every successful booking with "New booking: name, type, day and time, phone".
"""
prompt = prompt.replace("Call get_free_slots", "Call get_booked_times") + TOOLS_NOTE
FREE = cfg.get("mode") == "free"
if FREE:
    # Free mode: the business phone texted the caller a wa.me link, so the customer writes first.
    prompt = prompt.replace(
        "The customer called the clinic, nobody answered, and they received this message from you: \"Sorry we missed your call at {{business_name}}. What can we help you with?\" Everything you write now continues that chat.",
        "The customer called the clinic, nobody answered, and they got a text with a link to chat here on WhatsApp. Their first message may be a prefilled line like \"Hi, I just called\". If so, reply with a short greeting plus: \"Sorry we missed your call. What can we help you with?\" Otherwise respond to what they wrote.")
    prompt = prompt.replace("- escalate: sends a short alert to the business owner.", "- escalate: emails a short alert to the business owner.")


def node(name, type_, ver, params, pos, **extra):
    n = {"id": str(uuid.uuid4()), "name": name, "type": type_, "typeVersion": ver,
         "position": pos, "parameters": params}
    n.update(extra)
    return n


def http_auth():
    return {"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"}


CONFIG_JS = "const cfg = " + json.dumps(cfg, indent=2) + ";\n"

# ---------------- Workflow 1: missed call -> WhatsApp opener ----------------
voice_js = CONFIG_JS + r"""
const body = $input.first().json.body || {};
const caller = (body.From || '').replace(/[^0-9]/g, '');
const status = body.DialCallStatus || '';
return [{ json: {
  isStatus: status !== '',
  missed: ['no-answer', 'busy', 'failed'].includes(status),
  caller,
  dialTwiml: `<?xml version="1.0" encoding="UTF-8"?><Response><Dial timeout="${cfg.ring_seconds || 20}" action="${cfg.n8n_base_url}/webhook/missed-call-status-${cfg.webhook_secret}">${cfg.owner_phone}</Dial></Response>`,
  templatePayload: {
    messaging_product: 'whatsapp', to: caller, type: 'template',
    template: { name: cfg.wa_opener_template, language: { code: cfg.wa_template_language },
      components: [{ type: 'body', parameters: [{ type: 'text', text: cfg.business_name }] }] }
  }
}}];
"""

w1_nodes = [
    node("Incoming call (Twilio)", "n8n-nodes-base.webhook", 2,
         {"httpMethod": "POST", "path": f"missed-call-voice-{S}", "responseMode": "responseNode", "options": {}},
         [0, 0], webhookId=str(uuid.uuid4())),
    node("Dial finished (Twilio)", "n8n-nodes-base.webhook", 2,
         {"httpMethod": "POST", "path": f"missed-call-status-{S}", "responseMode": "responseNode", "options": {}},
         [0, 200], webhookId=str(uuid.uuid4())),
    node("Client config", "n8n-nodes-base.code", 2, {"jsCode": voice_js}, [240, 100]),
    node("Is dial result?", "n8n-nodes-base.if", 2,
         {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                         "conditions": [{"id": str(uuid.uuid4()), "leftValue": "={{ $json.isStatus }}",
                                         "rightValue": True, "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
          "options": {}}, [480, 100]),
    node("Ring owner", "n8n-nodes-base.respondToWebhook", 1.1,
         {"respondWith": "text", "responseBody": "={{ $json.dialTwiml }}",
          "options": {"responseHeaders": {"entries": [{"name": "Content-Type", "value": "text/xml"}]}}}, [720, 200]),
    node("Hang up", "n8n-nodes-base.respondToWebhook", 1.1,
         {"respondWith": "text", "responseBody": '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>',
          "options": {"responseHeaders": {"entries": [{"name": "Content-Type", "value": "text/xml"}]}}}, [720, 0]),
    node("Was it missed?", "n8n-nodes-base.if", 2,
         {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                         "conditions": [{"id": str(uuid.uuid4()), "leftValue": "={{ $json.missed }}",
                                         "rightValue": True, "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
          "options": {}}, [960, 0]),
    node("Send WhatsApp opener", "n8n-nodes-base.httpRequest", 4.2,
         {"method": "POST", "url": GRAPH, **http_auth(), "sendBody": True, "specifyBody": "json",
          "jsonBody": "={{ JSON.stringify($json.templatePayload) }}", "options": {}}, [1200, 0]),
]
w1_conn = {
    "Incoming call (Twilio)": {"main": [[{"node": "Client config", "type": "main", "index": 0}]]},
    "Dial finished (Twilio)": {"main": [[{"node": "Client config", "type": "main", "index": 0}]]},
    "Client config": {"main": [[{"node": "Is dial result?", "type": "main", "index": 0}]]},
    "Is dial result?": {"main": [[{"node": "Hang up", "type": "main", "index": 0}],
                                 [{"node": "Ring owner", "type": "main", "index": 0}]]},
    "Hang up": {"main": [[{"node": "Was it missed?", "type": "main", "index": 0}]]},
    "Was it missed?": {"main": [[{"node": "Send WhatsApp opener", "type": "main", "index": 0}], []]},
}

# ---------------- Workflow 2: WhatsApp inbound -> Claude agent -> reply ----------------
agent_js = CONFIG_JS + "const PROMPT = " + json.dumps(prompt) + ";\n" + r"""
const v = $input.first().json.body?.entry?.[0]?.changes?.[0]?.value;
const msg = v?.messages?.[0];
if (!msg) return [];                      // delivery/read receipts: nothing to do
const from = msg.from;
const text = msg.type === 'text' ? msg.text.body : '[The customer sent a ' + msg.type + '. Ask them to type it out.]';
const now = new Date();
const f = (o) => new Intl.DateTimeFormat('en-US', { timeZone: cfg.timezone, ...o }).format(now);
const vals = {
  business_name: cfg.business_name, today: f({ year: 'numeric', month: 'long', day: 'numeric' }),
  weekday: f({ weekday: 'long' }), now: f({ hour: 'numeric', minute: '2-digit' }), timezone: cfg.timezone,
  utc_offset: f({ timeZoneName: 'shortOffset' }).split(' ').pop(),
  customer_phone: '+' + from, clinic_phone: cfg.clinic_phone, address: cfg.address,
  default_language: cfg.default_language, slot_minutes: cfg.slot_minutes,
  services: cfg.services.join(', '),
  faqs: cfg.faqs.map(x => `  - ${x.q} ${x.a}`).join('\n') || '  (none yet)',
  prices: Object.keys(cfg.prices).length ? Object.entries(cfg.prices).map(([k, p]) => `${k}: ${p}`).join(', ') : 'not listed',
  appointment_types: cfg.appointment_types.map(t => '- ' + t).join('\n'),
  business_hours: Object.entries(cfg.business_hours).map(([d, h]) => `- ${d}: ${h}`).join('\n'),
  confirmation_enabled: String(cfg.confirmation_enabled),
};
const systemPrompt = PROMPT.replace(/\{\{(\w+)\}\}/g, (m, k) => (k in vals ? String(vals[k]) : m));
return [{ json: { from, text, systemPrompt } }];
"""

owner_digits = cfg["owner_phone"].replace("+", "")
escalate_body = (
    '={"messaging_product":"whatsapp","to":"' + owner_digits + '","type":"template","template":{"name":"'
    + cfg.get("wa_owner_template", "owner_alert") + '","language":{"code":"' + cfg["wa_template_language"]
    + '"},"components":[{"type":"body","parameters":[{"type":"text","text":{{ JSON.stringify($fromAI("message", "One short line for the owner: what happened, customer name, phone, time if booked", "string")) }}}]}]}}'
)
cal = {"__rl": True, "mode": "id", "value": cfg["google_calendar_id"]}

w2_nodes = [
    node("Meta verify (GET)", "n8n-nodes-base.webhook", 2,
         {"httpMethod": "GET", "path": f"whatsapp-{S}", "responseMode": "responseNode", "options": {}},
         [0, -200], webhookId=str(uuid.uuid4())),
    node("Answer Meta challenge", "n8n-nodes-base.respondToWebhook", 1.1,
         {"respondWith": "text",
          "responseBody": "={{ $json.query['hub.verify_token'] === '" + cfg["wa_verify_token"] + "' ? $json.query['hub.challenge'] : 'forbidden' }}",
          "options": {}}, [240, -200]),
    node("WhatsApp message in", "n8n-nodes-base.webhook", 2,
         {"httpMethod": "POST", "path": f"whatsapp-{S}", "responseMode": "onReceived", "options": {}},
         [0, 0], webhookId=str(uuid.uuid4())),
    node("Read message + build prompt", "n8n-nodes-base.code", 2, {"jsCode": agent_js}, [240, 0]),
    node("Booking agent", "@n8n/n8n-nodes-langchain.agent", 1.7,
         {"promptType": "define", "text": "={{ $json.text }}",
          "options": {"systemMessage": "={{ $json.systemPrompt }}", "maxIterations": 10}}, [480, 0]),
    node("Claude", "@n8n/n8n-nodes-langchain.lmChatAnthropic", 1.3,
         {"model": {"__rl": True, "mode": "id", "value": "claude-sonnet-5-5"},
          "options": {"maxTokensToSample": 1024}}, [360, 240]),
    node("Chat memory (per phone)", "@n8n/n8n-nodes-langchain.memoryBufferWindow", 1.3,
         {"sessionIdType": "customKey", "sessionKey": "={{ $('Read message + build prompt').item.json.from }}",
          "contextWindowLength": 30}, [500, 240]),
    node("get_booked_times", "n8n-nodes-base.googleCalendarTool", 1.3,
         {"descriptionType": "manual",
          "toolDescription": "Get events already booked between two times. Use it to work out free slots.",
          "operation": "getAll", "calendar": cal, "returnAll": True,
          "timeMin": "={{ $fromAI('after', 'Range start, ISO 8601 with UTC offset', 'string') }}",
          "timeMax": "={{ $fromAI('before', 'Range end, ISO 8601 with UTC offset', 'string') }}",
          "options": {}}, [640, 240]),
    node("book_appointment", "n8n-nodes-base.googleCalendarTool", 1.3,
         {"descriptionType": "manual",
          "toolDescription": "Book an appointment. Only call after the customer picked a slot and gave their name.",
          "operation": "create", "calendar": cal,
          "start": "={{ $fromAI('start', 'Start, ISO 8601 with UTC offset', 'string') }}",
          "end": "={{ $fromAI('end', 'End, ISO 8601 with UTC offset', 'string') }}",
          "additionalFields": {
              "summary": "={{ $fromAI('summary', 'Appointment type and customer name', 'string') }}",
              "description": "={{ 'Booked by WhatsApp assistant. Phone: +' + $('Read message + build prompt').item.json.from + '. ' + $fromAI('notes', 'Short notes from the chat', 'string') }}"}},
         [780, 240]),
    node("escalate", "n8n-nodes-base.httpRequestTool", 4.2,
         {"toolDescription": "Send a short WhatsApp alert to the business owner.",
          "method": "POST", "url": GRAPH, **http_auth(), "sendBody": True, "specifyBody": "json",
          "jsonBody": escalate_body, "options": {}}, [920, 240]),
    node("Send reply", "n8n-nodes-base.httpRequest", 4.2,
         {"method": "POST", "url": GRAPH, **http_auth(), "sendBody": True, "specifyBody": "json",
          "jsonBody": "={{ JSON.stringify({ messaging_product: 'whatsapp', to: $('Read message + build prompt').item.json.from, type: 'text', text: { body: $json.output } }) }}",
          "options": {}}, [840, 0]),
]
if FREE:
    for i, n in enumerate(w2_nodes):
        if n["name"] == "Claude":
            w2_nodes[i] = node("Claude", "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", 1.2,
                               {"modelName": cfg.get("gemini_model", "models/gemini-3-flash-preview"),
                                "options": {"maxOutputTokens": 1024}}, n["position"])
            w2_nodes[i]["name"] = "Gemini (free tier)"
        if n["name"] == "escalate":
            w2_nodes[i] = node("escalate", "n8n-nodes-base.gmailTool", 2.1,
                               {"descriptionType": "manual",
                                "toolDescription": "Email a short alert to the business owner.",
                                "resource": "message", "operation": "send",
                                "sendTo": cfg["owner_email"],
                                "subject": "={{ 'Booking assistant: ' + $fromAI('subject', 'Short subject, e.g. New booking or Needs a call back', 'string') }}",
                                "emailType": "text",
                                "message": "={{ $fromAI('message', 'What happened, customer name, phone, time if booked', 'string') }}",
                                "options": {"appendAttribution": False}}, n["position"])

model_name = "Gemini (free tier)" if FREE else "Claude"
w2_conn = {
    "Meta verify (GET)": {"main": [[{"node": "Answer Meta challenge", "type": "main", "index": 0}]]},
    "WhatsApp message in": {"main": [[{"node": "Read message + build prompt", "type": "main", "index": 0}]]},
    "Read message + build prompt": {"main": [[{"node": "Booking agent", "type": "main", "index": 0}]]},
    "Booking agent": {"main": [[{"node": "Send reply", "type": "main", "index": 0}]]},
    model_name: {"ai_languageModel": [[{"node": "Booking agent", "type": "ai_languageModel", "index": 0}]]},
    "Chat memory (per phone)": {"ai_memory": [[{"node": "Booking agent", "type": "ai_memory", "index": 0}]]},
    "get_booked_times": {"ai_tool": [[{"node": "Booking agent", "type": "ai_tool", "index": 0}]]},
    "book_appointment": {"ai_tool": [[{"node": "Booking agent", "type": "ai_tool", "index": 0}]]},
    "escalate": {"ai_tool": [[{"node": "Booking agent", "type": "ai_tool", "index": 0}]]},
}


# ---------------- Workflow 3: appointment reminder (add-on) ----------------
rem = cfg.get("addons", {}).get("reminder", {})
REM_TEMPLATE = rem.get("template", "appointment_reminder")
reminder_js = CONFIG_JS + r"""
// Keep events that start tomorrow and carry a phone in the description ("Phone: +905...").
const sent = $getWorkflowStaticData('global');
sent.ids = sent.ids || {};
const out = [];
for (const it of $input.all()) {
  const e = it.json;
  if (!e.id || sent.ids[e.id]) continue;
  const m = String(e.description || '').match(/Phone:\s*\+?(\d{8,15})/);
  if (!m) continue;
  const start = new Date(e.start.dateTime || e.start.date);
  const when = new Intl.DateTimeFormat('en-US', { timeZone: cfg.timezone, weekday: 'long',
    hour: 'numeric', minute: '2-digit' }).format(start);
  sent.ids[e.id] = Date.now();
  out.push({ json: { to: m[1], business: cfg.business_name, when, summary: e.summary || '' } });
}
// forget ids older than 7 days
for (const [k, t] of Object.entries(sent.ids)) if (Date.now() - t > 7 * 864e5) delete sent.ids[k];
return out;
"""
w3_nodes = [
    node("Every day 10:00", "n8n-nodes-base.scheduleTrigger", 1.2,
         {"rule": {"interval": [{"triggerAtHour": rem.get("send_hour", 10)}]}}, [0, 0]),
    node("Tomorrow's appointments", "n8n-nodes-base.googleCalendar", 1.3,
         {"operation": "getAll", "calendar": cal, "returnAll": True,
          "timeMin": "={{ $now.plus({days: 1}).startOf('day').toISO() }}",
          "timeMax": "={{ $now.plus({days: 1}).endOf('day').toISO() }}",
          "options": {"singleEvents": True}}, [240, 0], alwaysOutputData=False),
    node("Pick phone + time", "n8n-nodes-base.code", 2, {"jsCode": reminder_js}, [480, 0]),
    node("Send reminder", "n8n-nodes-base.httpRequest", 4.2,
         {"method": "POST", "url": GRAPH, **http_auth(), "sendBody": True, "specifyBody": "json",
          "jsonBody": "={{ JSON.stringify({ messaging_product: 'whatsapp', to: $json.to, type: 'template', template: { name: '"
                      + REM_TEMPLATE + "', language: { code: '" + cfg["wa_template_language"]
                      + "' }, components: [{ type: 'body', parameters: [{ type: 'text', text: $json.business }, { type: 'text', text: $json.when }] }] } }) }}",
          "options": {}}, [720, 0], onError="continueRegularOutput"),
]
w3_conn = {
    "Every day 10:00": {"main": [[{"node": "Tomorrow's appointments", "type": "main", "index": 0}]]},
    "Tomorrow's appointments": {"main": [[{"node": "Pick phone + time", "type": "main", "index": 0}]]},
    "Pick phone + time": {"main": [[{"node": "Send reminder", "type": "main", "index": 0}]]},
}

workflows = [("whatsapp-agent", "WhatsApp booking agent", w2_nodes, w2_conn)]
if not FREE:  # free mode: MacroDroid on the business phone handles missed calls
    workflows.insert(0, ("missed-call", "Missed call -> WhatsApp", w1_nodes, w1_conn))
if rem.get("enabled", True):
    workflows.append(("reminder", "Appointment reminder", w3_nodes, w3_conn))
for suffix, name, nodes, conn in workflows:
    wf = {"name": f"{cfg['business_name']} | {name}", "nodes": nodes, "connections": conn,
          "settings": {"executionOrder": "v1", "timezone": cfg["timezone"]}, "pinData": {}, "active": False}
    p = out / f"{cfg['slug']}-{suffix}.json"
    p.write_text(json.dumps(wf, indent=2))
    print("wrote", p)
