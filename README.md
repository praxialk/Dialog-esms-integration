# Dialog eSMS Integration — Full Feature Reference

---

## What It Is
A full Odoo 19 integration with **Dialog eSMS** (e-sms.dialog.lk) — Sri Lanka's SMS gateway. It handles authentication, bulk sending, birthday automation, delivery tracking, and contact management entirely within Odoo.

---

## 1. API Layer (`models/esms_api.py`)

**Model:** `esms.api` (Abstract — no DB table, pure helper)

| Feature | Detail |
|---|---|
| **Login / Token** | POSTs credentials to `esms.dialog.lk/api/v2/user/login`, stores JWT token in `ir.config_parameter` |
| **Auto-refresh** | Checks token expiry with a 5-minute buffer — refreshes automatically before sending |
| **Wallet balance** | Reads and stores wallet balance from every login response |
| **Send SMS** | POSTs to `e-sms.dialog.lk/api/v2/sms` — sends up to 1,000 numbers per call |
| **Check status** | POSTs to `e-sms.dialog.lk/api/v2/sms/check-transaction` to pull delivery status |
| **Number normalisation** | Converts `07X`, `947X`, `7X` formats → standard 9-digit `7XXXXXXXX` before sending |
| **Transaction ID** | Auto-generates 18-digit unique IDs (timestamp + 6 random digits) |
| **Timeouts** | Login: 15s · Send: 30s · Status check: 15s |

---

## 2. Settings Page (`Settings → Dialog eSMS`)

| Setting | What it does |
|---|---|
| **Username** | eSMS account login |
| **Password** | eSMS account password (masked) |
| **Test Connection** | Validates credentials live, shows wallet balance |
| **Wallet Balance** | Displays last-fetched balance (read-only) |
| **Default Sender ID** | Pre-fills Sender ID in every new campaign (max 11 chars, must be approved by Dialog) |
| **Default Payment Method** | Wallet or Package — pre-fills in wizard |
| **Birthday SMS Template** | Message sent automatically on birthdays. Supports `{name}` and `{company}` variables |

All settings are stored in `ir.config_parameter` (system parameters).

---

## 3. Send SMS Campaign Wizard (`Dialog eSMS → Send SMS Campaign`)

### Section 1 — Recipients

| Mode | Who receives |
|---|---|
| **Selected Contacts** | Only contacts you manually pick |
| **All Contacts** | Every active contact in Odoo |
| **All Active Customers** | Contacts with at least one sale (`customer_rank > 0`) |
| **By Contact Tag** | Contacts matching selected tag(s) |
| **By Country** | Contacts in a specific country |

- Opt-out contacts are **always excluded** from every mode
- Live preview shows **estimated recipient count** + **first 5 numbers**

### Section 2 — Message

- Free-text message box
- `{name}` → replaced with each contact's name
- `{company}` → replaced with your company name
- **Character counter** (turns orange >160, red >320)
- **SMS parts counter** (1 part = 1 credit per recipient)
- **Personalise toggle** — when ON: one API call per contact (personal), when OFF: one bulk batch call (fast)

### Section 3 — Sending Options

- **Sender ID** — override default for this campaign
- **Payment Method** — Wallet or Package
- **Delivery Report URL** — optional webhook for delivery callbacks

### After Sending

- Creates a **Campaign Log** record with full details
- Shows success/warning/danger notification
- Opens the log record directly

---

## 4. Contact Extensions (`res.partner`)

**New fields on every Contact:**

| Field | Purpose |
|---|---|
| **SMS Mobile Number** | Primary number for SMS (separate from phone) — accepts `7X`, `07X`, `947X` formats |
| **Birthday** | Date used by birthday cron job |
| **Exclude from SMS Campaigns** | Opt-out flag — contact never receives any SMS when ticked |

**New UI elements:**
- **"Send SMS" smart button** on the contact form — opens wizard pre-filled for that contact
- **SMS tab** on the contact form — shows all 3 fields above with format help text
- **"Send SMS to Selected" action** in the Action menu of the Contacts list — opens wizard pre-filled with all ticked contacts

---

## 5. Campaign Logs (`Dialog eSMS → Campaign Logs`)

Every send — manual or automated — creates a log record with:

| Field | Detail |
|---|---|
| Campaign Name | Label you gave the campaign |
| Message | Full SMS text sent |
| Recipients | Count of numbers successfully sent |
| Sender ID | Mask used |
| Payment Method | Wallet or Package |
| Cost (LKR) | eSMS-reported cost |
| Wallet Balance | Balance after send |
| Campaign ID | eSMS campaign reference |
| Transaction ID | Your transaction reference |
| Delivery Status | pending / running / completed (from eSMS) |
| Status | success / failed / pending |
| Errors | Any error messages |

**"Refresh" button** — pulls latest delivery status from eSMS API on demand (available in list and form).

**Search & filter:**
- Search by campaign name, campaign ID, transaction ID
- Filter: Successful / Failed / Pending / Today
- Group by: Status / Sent On (Day) / Payment Method

---

## 6. Automated Birthday SMS (Daily Cron)

- Runs **every day at 08:00 AM** server time
- Finds all active contacts where `esms_birthday` matches today's month and day
- Skips anyone with opt-out ticked or no mobile number
- Sends the **Birthday SMS Template** from Settings with `{name}` and `{company}` filled
- Creates a log record for every contact attempted (success or failure)
- Logs a summary count to the server log

---

## 7. Navigation Menu

```
Dialog eSMS  (top menu)
├── Send SMS Campaign    → Opens wizard
├── Campaign Logs        → Opens log list
└── Configuration        → Opens Settings → Dialog eSMS
```

---

## 8. Security & Access

| Role | Campaign Logs | Wizard |
|---|---|---|
| **Regular User** | Read + Create | Full access |
| **System/Manager** | Full CRUD | Full access |

---

## 9. Error Handling

| Situation | What happens |
|---|---|
| No credentials set | Clear UserError: "Go to Settings → Dialog eSMS and enter credentials" |
| Wrong credentials | UserError with eSMS error code (115 = wrong password, 116 = account locked) |
| Invalid phone numbers | Silently skipped with a server log warning, others still sent |
| No valid numbers at all | UserError with diagnostic checklist |
| Partial send failure | Warning notification, errors saved in log |
| Connection timeout | UserError with connection error message |
