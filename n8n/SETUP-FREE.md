# Free version ($0/month)

```
Customer calls business, nobody answers
  └─ MacroDroid on the business's Android phone texts the caller:
     "Sorry we missed your call. Tap to book on WhatsApp: wa.me/<number>?text=Hi, I just called"
Customer taps, WhatsApp opens, they send the message (customer-initiated = free)
  └─ Meta webhook ──> n8n on Oracle (free) ──> Gemini free tier + Google Calendar
     ──> WhatsApp reply (free) + Gmail alert to the owner (free)
```

## What you need (all free)
- Oracle Cloud Always Free account
- Meta developer account (WhatsApp Cloud API)
- Google account (Gemini API key from aistudio.google.com, Google Calendar, Gmail)
- An Android phone at the business with MacroDroid (free version allows 5 macros)

## 1. Server and n8n
Follow [SETUP.md](SETUP.md) sections 1 and 2. Same steps.

## 2. WhatsApp (Meta Cloud API)
1. developers.facebook.com → Create app → Business → add WhatsApp.
2. **For your demo:** use Meta's free **test number**. It can message up to 5 phone numbers you verify, which is enough to demo.
3. **For a real client:** add the client's WhatsApp number. Note: a number on the Cloud API can only stay in the WhatsApp Business app if Meta's "coexistence" onboarding is offered in that country. Otherwise use a separate number (a cheap SIM) for the booking line.
4. Make a System User token with `whatsapp_business_messaging`. Note the Phone number ID.
5. No templates needed in the free version.
6. Webhook URL: `https://YOUR_DOMAIN/webhook/whatsapp-<webhook_secret>`, verify token = `wa_verify_token`, subscribe to **messages**.

## 3. Build and import
```bash
cp client.free.example.json clients/<slug>.json   # fill it in, keep "mode": "free"
python3 build.py clients/<slug>.json ../system_prompt.md out-free
```
Import `out-free/<slug>-whatsapp-agent.json` in n8n, then set credentials:
- **Header Auth** "Meta WhatsApp": `Authorization` = `Bearer <token>`, on **Send reply**.
- **Google Gemini (PaLM) API** with your AI Studio key, on **Gemini (free tier)**.
- **Google Calendar OAuth2** on get_booked_times and book_appointment.
- **Gmail OAuth2** on escalate.
Activate the workflow, then set the webhook in Meta (step 2.6).

## 4. MacroDroid on the business phone
1. Install MacroDroid from Google Play, allow Phone and SMS permissions.
2. Add Macro:
   - **Trigger:** Call → Call Missed → Any number.
   - **Action:** Messaging → Send SMS → To: `[call_number]` (magic text), message:
     ```
     Sorry we missed your call at Bayfront Dental. Tap here to book or ask us anything on WhatsApp: https://wa.me/15550001111?text=Hi%2C%20I%20just%20called
     ```
     (Use the WhatsApp number in international format without + or spaces.)
   - **Constraint (recommended):** skip contacts the business saved as family/friends, so they do not get the text.
3. Test: call the phone from another phone, don't answer, check the SMS arrives.
4. Keep MacroDroid excluded from battery optimisation (Settings → Apps → MacroDroid → Battery → Unrestricted), or Android may kill it.

## 5. Test
1. Miss a call → get the SMS → tap the link → send "Hi, I just called".
2. The bot should greet, say sorry for the missed call and ask what you need.
3. Book a slot. Check Google Calendar and the owner's email.
4. Try "is this a bot", a Saturday request, "my face is swollen" (must email the owner), "stop".

## Limits of the free version
- Needs an Android phone. iPhones cannot auto-text missed calls.
- Fewer replies than the paid version, because the customer must tap a link.
- Gemini free tier has rate limits and Google may use free-tier data to improve its products. Fine for demos; for paying clients, move to a paid key.
- Chat memory resets when n8n restarts.
