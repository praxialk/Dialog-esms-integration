no# Dialog eSMS Integration — Functional Documentation
**Module:** `dialog_esms_integration`
**Version:** 19.0.1.0.0
**Platform:** Odoo 19 Enterprise
**Author:** Pravinda Liyanage
**Last Updated:** March 2026

---

## Table of Contents

1. [Overview](#overview)
2. [System Architecture](#system-architecture)
3. [Installation & Configuration](#installation--configuration)
4. [Module Settings](#module-settings)
5. [Contact Extensions](#contact-extensions)
6. [Sending an SMS Campaign](#sending-an-sms-campaign)
7. [Campaign Logs](#campaign-logs)
8. [Automated Birthday SMS](#automated-birthday-sms)
9. [Access Rights & Security](#access-rights--security)
10. [API Reference](#api-reference)
11. [Data Reference](#data-reference)
12. [Error Reference](#error-reference)

---

## Overview

The **Dialog eSMS Integration** module connects Odoo 19 with Dialog eSMS (e-sms.dialog.lk) — Sri Lanka's commercial SMS gateway. It enables businesses to send targeted SMS campaigns to contacts, automate birthday messages, and track delivery status — all from within Odoo.

**Key capabilities:**
- Bulk SMS campaigns with 5 recipient targeting modes
- Per-contact personalisation with dynamic variables
- Automated daily birthday SMS delivery
- Full campaign log with cost, delivery status, and error tracking
- One-click SMS send from any contact record
- Credentials and defaults managed from Odoo Settings

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                           ODOO 19                                   │
│                                                                     │
│  ┌──────────────┐   ┌──────────────────┐   ┌─────────────────────┐ │
│  │  res.partner │   │ esms.sms.wizard│   │   esms.sms.log    │ │
│  │  (contacts)  │──▶│  (send wizard)   │──▶│   (campaign log)    │ │
│  └──────────────┘   └────────┬─────────┘   └─────────────────────┘ │
│                              │                                      │
│                    ┌─────────▼─────────┐                           │
│                    │  esms.api  │                           │
│                    │  (API helper)     │                           │
│                    └─────────┬─────────┘                           │
│                              │                                      │
│                    ┌─────────▼─────────┐                           │
│                    │ ir.config.param   │                           │
│                    │ (credentials,     │                           │
│                    │  token, balance)  │                           │
│                    └───────────────────┘                           │
└──────────────────────────────┬──────────────────────────────────────┘
                               │  HTTPS
                    ┌──────────▼──────────┐
                    │   Dialog eSMS API   │
                    │  esms.dialog.lk     │
                    └─────────────────────┘
```

**Component Roles:**

| Component | Type | Role |
|---|---|---|
| `esms.api` | AbstractModel | All HTTP communication with Dialog eSMS |
| `esms.sms.log` | Model | Permanent record of every send |
| `esms.sms.wizard` | TransientModel | UI wizard for composing and sending campaigns |
| `res.config.settings` | Inherited | Credentials and default configuration |
| `res.partner` | Inherited | SMS fields and birthday cron |

---

## Installation & Configuration

### Prerequisites
- Odoo 19 Enterprise
- Dialog eSMS account at [e-sms.dialog.lk](https://e-sms.dialog.lk)
- `requests` Python library (included with Odoo)

### Installing the Module
1. Place the `dialog_esms_integration` folder in your Odoo addons path
2. Restart the Odoo server
3. Go to **Settings → Apps**
4. Search for **Dialog eSMS Integration**
5. Click **Install**

### First-Time Setup
After installation, credentials must be configured before any SMS can be sent:

1. Go to **Settings → Dialog eSMS**
2. Enter your **Username** (your eSMS login — typically your mobile number)
3. Enter your **Password**
4. Click **Test Connection**
5. On success, the Wallet Balance will display
6. Click **Save**

---

## Module Settings

**Location:** Settings → Dialog eSMS (within the Settings app)

---

### API Credentials

| Field | Description | Format |
|---|---|---|
| **Username** | Your Dialog eSMS account username | Mobile number (e.g. 947XXXXXXXX) |
| **Password** | Your Dialog eSMS account password | Masked input |
| **Test Connection** | Validates credentials against eSMS API | Button |
| **Wallet Balance** | Last fetched balance in LKR | Read-only, auto-populated on Test |

> **How credentials are stored:** Credentials are saved in Odoo's `ir.config_parameter` system (database-level key-value store). They are never stored in source code or log files.

> **Token management:** On first use after configuration (or after token expiry), the module automatically logs in to eSMS and stores the JWT token. The token is valid for 12 hours and is refreshed automatically with a 5-minute safety buffer before expiry. You do not need to manage tokens manually.

---

### SMS Defaults

These values pre-fill the Send SMS wizard. They can be overridden per campaign.

| Field | Description | Constraint |
|---|---|---|
| **Default Sender ID** | Name shown as sender on recipient's phone | Max 11 characters. Must be pre-approved by Dialog eSMS |
| **Default Payment Method** | How the cost is charged: **Wallet** (deducted from eSMS wallet) or **Package** (deducted from SMS package) | — |

---

### Birthday SMS Template

| Field | Description |
|---|---|
| **Birthday Message** | Template text sent automatically to contacts on their birthday |

**Supported variables:**

| Variable | Replaced With |
|---|---|
| `{name}` | The contact's full name |
| `{company}` | Your company name (from Odoo company settings) |

**Default template:**
```
Happy Birthday {name}! Wishing you a wonderful day. - {company}
```

---

## Contact Extensions

The module adds three new fields to every contact (`res.partner`) record, accessible on the **SMS tab** of the contact form.

---

### SMS Tab Fields

| Field | Description | Notes |
|---|---|---|
| **SMS Mobile Number** | Primary mobile number used for all SMS campaigns | If filled, takes priority over the standard Phone field |
| **Birthday** | Contact's date of birth | Used exclusively by the birthday cron |
| **Exclude from SMS Campaigns** | Opt-out flag | When ticked, this contact is excluded from ALL campaigns regardless of mode |

### Accepted Phone Number Formats

The module automatically normalises phone numbers before sending. All three formats are accepted:

| Input Format | Example | Result |
|---|---|---|
| 9-digit (no prefix) | `771234567` | `771234567` |
| 10-digit (local) | `0771234567` | `771234567` |
| 11-digit (international) | `94771234567` | `771234567` |

Numbers that do not match any accepted format are **silently skipped** (a warning is written to the server log) and the campaign continues for valid numbers.

### Mobile Number Priority

When resolving the mobile number for a contact, the module uses this priority:

```
1. esms_mobile  (SMS-specific number)
2. phone              (standard Odoo phone field)
```

---

### Smart Button — "Send SMS"

A **Send SMS** button (chat bubble icon) appears in the top button bar of every contact form.

**Behaviour:**
- Opens the Send SMS wizard pre-filled with this contact as the recipient
- Raises an error if the contact has no mobile number
- Raises an error if the contact has **Exclude from SMS Campaigns** ticked

---

### List View Action — "Send SMS to Selected"

When contacts are ticked in the **Contacts list view**, the **Action** menu includes **Send SMS to Selected**.

**Behaviour:**
- Opens the Send SMS wizard with all selected contacts pre-loaded
- Recipient mode is automatically set to **Selected Contacts**

---

## Sending an SMS Campaign

**Location:** Dialog eSMS → Send SMS Campaign (or from Contacts list)

The Send SMS wizard has three sections.

---

### Section 1 — Who Receives This SMS

**Campaign Name** (required)
Internal label used in Campaign Logs. Not visible to recipients.

**Send To** (required) — five modes:

| Mode | Who Receives | Additional Input |
|---|---|---|
| **Selected Contacts** | Only contacts you manually pick | Contact picker (many2many) |
| **All Contacts** | Every active contact in Odoo | None |
| **All Active Customers** | Contacts with `customer_rank > 0` (have purchased at least once) | None |
| **By Contact Tag** | Contacts assigned the selected tag(s) | Tag picker (many2many) |
| **By Country** | Contacts in the selected country | Country picker |

> In every mode, contacts with **Exclude from SMS Campaigns** ticked are always excluded.

**Live Preview** (auto-computed, read-only)

| Field | Shows |
|---|---|
| **Estimated Recipients** | Count of valid mobile numbers that will receive the SMS |
| **First 5 Numbers** | Preview of the first 5 normalised numbers |

---

### Section 2 — Write Your Message

**Personalise with {name}** (toggle)

| State | Behaviour | Speed |
|---|---|---|
| OFF (default) | One bulk API request per 1,000 contacts. `{company}` is replaced. `{name}` is NOT replaced. | Fastest |
| ON | One API request per contact. Both `{name}` and `{company}` are replaced individually. | Slower (scales with recipient count) |

**Message** (required)
Free text. Supports:
- `{name}` — replaced with contact name (only when Personalise is ON)
- `{company}` — replaced with your company name (always)

**Character Counter** (auto-computed)

| Characters | SMS Parts | Credit Cost Per Recipient |
|---|---|---|
| 1 – 160 | 1 | 1 credit |
| 161 – 320 | 2 | 2 credits |
| 321 – 480 | 3 | 3 credits |
| 480+ | Calculated | 1 credit per 160 chars |

> The character counter turns **orange** above 160 and **red** above 320.

---

### Section 3 — Sending Options

| Field | Description | Default |
|---|---|---|
| **Sender ID / Mask** | Overrides the default Sender ID for this campaign only | From Settings |
| **Payment Method** | Wallet or Package for this campaign only | From Settings |
| **Delivery Report URL** | Your server URL that receives eSMS delivery callbacks | Empty |

---

### Sending

Click **Send SMS Now**. A confirmation dialog appears. Confirm to proceed.

**What happens:**
1. Partners are resolved based on the selected mode
2. Mobile numbers are extracted and normalised
3. For bulk mode: numbers are batched in groups of 1,000 and sent
4. For personalised mode: one API call is made per contact
5. A **Campaign Log** record is created
6. A notification appears with the result

**Result notifications:**

| Type | Condition | Message |
|---|---|---|
| ✅ Success | All sent, no errors | Count sent + Campaign ID + Wallet balance |
| ⚠️ Warning | Partial success | Count sent + count failed |
| ❌ Danger | All failed | Error message from first failure |

---

## Campaign Logs

**Location:** Dialog eSMS → Campaign Logs

Every send — manual or automated — creates a permanent log record. Logs are read-only; they cannot be edited by users.

---

### List View

Rows are colour-coded:
- **Green** — status = Success
- **Red** — status = Failed
- **Grey** — status = Pending

Default columns (some optional, shown with toggle):

| Column | Description |
|---|---|
| Sent On | Timestamp of the send |
| Campaign | Campaign name |
| Recipients | Number of contacts the SMS was sent to |
| Sender ID | Mask used |
| Payment | Wallet or Package |
| Cost (LKR) | eSMS-reported cost |
| Balance | Wallet balance after send |
| Campaign ID | eSMS campaign reference (optional) |
| Txn ID | Transaction ID (optional) |
| Delivery | eSMS delivery status — pending/running/completed |
| Status | success / failed / pending (badge) |

**Refresh button** (per row) — pulls the latest delivery status from eSMS for that campaign.

---

### Form View

Full detail of a single campaign:

**Header:**
- **Refresh Delivery Status** button
- Status bar: Pending → Success / Failed

**Campaign Info:**
- Sent On, Sent By, Recipients, Sender ID, Payment Method, Delivery Report URL

**eSMS Details:**
- Campaign ID, Transaction ID, Cost (LKR), Wallet Balance, Delivery Status

**Message Sent:**
- Full SMS text that was sent

**Errors / Comments:**
- Only shown when errors exist. Contains error messages from failed sends.

---

### Search & Filter

**Searchable by:** Campaign Name, Campaign ID, Transaction ID

**Quick Filters:**
- Successful
- Failed
- Pending
- Today

**Group By:**
- Status
- Sent On (Day)
- Payment Method

---

## Automated Birthday SMS

The module installs a scheduled action that runs automatically every day.

**Schedule:** Daily at **08:00 AM** server time
**Cron name:** `Dialog eSMS: Send Birthday Messages`

---

### How It Works

1. At 08:00 AM, Odoo runs `res.partner.cron_esms_birthday_sms()`
2. All active contacts with `esms_birthday` set are fetched
3. Contacts where the stored birthday's **month and day** match today are selected
4. Each selected contact is checked:
   - If **Exclude from SMS Campaigns** is ticked → skipped
   - If no mobile number → skipped (warning in server log)
5. For each valid contact, the **Birthday SMS Template** is formatted:
   - `{name}` → contact's name
   - `{company}` → your company name
6. The SMS is sent using the default Sender ID and Payment Method from Settings
7. A **Campaign Log** record is created for each contact (success or failure)
8. A summary is written to the server log

---

### Requirements for a Contact to Receive a Birthday SMS

All four must be true:

```
✓ esms_birthday is set (not empty)
✓ Birthday month and day match today
✓ esms_opt_out = False
✓ esms_mobile or phone is filled
```

---

### Enabling / Disabling

To disable the birthday cron:
1. Go to **Settings → Technical → Automation → Scheduled Actions**
2. Search for **Dialog eSMS: Send Birthday Messages**
3. Toggle the **Active** field

---

## Access Rights & Security

### Permission Matrix

| Action | Regular User | System / Manager |
|---|---|---|
| View campaign logs | ✓ | ✓ |
| Create campaign logs (via wizard) | ✓ | ✓ |
| Edit campaign logs | ✗ | ✓ |
| Delete campaign logs | ✗ | ✓ |
| Open and use Send SMS wizard | ✓ | ✓ |
| Access Settings → Dialog eSMS | ✗ | ✓ |
| Trigger birthday cron manually | ✗ | ✓ |

### Credential Security

- Credentials are stored in `ir.config_parameter` — not in source code
- The password field is masked in the UI at all times
- JWT tokens are stored in `ir.config_parameter` and never exposed in views
- Tokens expire automatically (12 hours) and are refreshed silently

---

## API Reference

### External Endpoints Used

| Endpoint | Method | Timeout | Purpose |
|---|---|---|---|
| `https://esms.dialog.lk/api/v2/user/login` | POST | 15s | Authenticate and obtain JWT token |
| `https://e-sms.dialog.lk/api/v2/sms` | POST | 30s | Send SMS campaign |
| `https://e-sms.dialog.lk/api/v2/sms/check-transaction` | POST | 15s | Check delivery status |

---

### Login Request

```json
POST https://esms.dialog.lk/api/v2/user/login
Content-Type: application/json

{
  "username": "947XXXXXXXX",
  "password": "yourpassword"
}
```

**Success Response:**
```json
{
  "status": "success",
  "token": "eyJ...",
  "expiration": 43200,
  "userData": {
    "walletBalance": "250.00"
  }
}
```

**Failure Response:**
```json
{
  "status": "fail",
  "errCode": "115",
  "comment": "Invalid credentials"
}
```

---

### Send SMS Request

```json
POST https://e-sms.dialog.lk/api/v2/sms
Authorization: Bearer {token}
Content-Type: application/json

{
  "msisdn": [
    {"mobile": "771234567"},
    {"mobile": "779876543"}
  ],
  "message": "Hello {name}!",
  "transaction_id": 260304110000123456,
  "payment_method": 0,
  "sourceAddress": "MyBrand",
  "push_notification_url": "https://yoursite.com/sms/callback"
}
```

**Success Response:**
```json
{
  "status": "success",
  "comment": "Campaign submitted",
  "data": {
    "campaignId": "1234567",
    "campaignCost": "4.50",
    "walletBalance": "245.50"
  }
}
```

> **Important:** The HTTP status code is always 200. You must check `response.status` in the body to determine success or failure.

---

### Check Status Request

```json
POST https://e-sms.dialog.lk/api/v2/sms/check-transaction
Authorization: Bearer {token}
Content-Type: application/json

{
  "transaction_id": 260304110000123456
}
```

---

### Transaction ID Format

Transaction IDs are auto-generated in this format:

```
YYMMDDHHmmss + 6 random digits
Example: 260304143022847291
         └──────────────┘└────┘
           timestamp    random
```

Maximum 18 digits as per eSMS specification.

---

## Data Reference

### ir.config_parameter Keys

All module configuration is stored under the `esms.*` namespace:

| Key | Type | Description | Set By |
|---|---|---|---|
| `esms.username` | string | eSMS account username | Settings page |
| `esms.password` | string | eSMS account password | Settings page |
| `esms.token` | string | Current JWT bearer token | Auto (on login) |
| `esms.token_expiry` | ISO datetime | Token expiry timestamp | Auto (on login) |
| `esms.wallet_balance` | string | Last known wallet balance | Auto (on login) |
| `esms.default_mask` | string | Default sender ID | Settings page |
| `esms.payment_method` | string ('0' or '4') | Default payment method | Settings page |
| `esms.birthday_message` | string | Birthday SMS template | Settings page |

---

### esms.sms.log Field Reference

| Field | Type | Description |
|---|---|---|
| `campaign_name` | Char | Campaign label (internal use) |
| `message` | Text | Full SMS text sent |
| `recipient_count` | Integer | Count of recipients SMS was sent to |
| `campaign_id` | Char | eSMS-assigned campaign ID |
| `transaction_id` | Char | Module-generated transaction reference |
| `campaign_cost` | Float (10,2) | Cost of campaign in LKR |
| `wallet_balance` | Float (10,2) | Wallet balance after campaign |
| `source_address` | Char | Sender ID used |
| `payment_method` | Selection | '0' = Wallet, '4' = Package |
| `push_url` | Char | Delivery callback URL used |
| `status` | Selection | 'pending' / 'success' / 'failed' |
| `campaign_status` | Char | eSMS status: pending / running / completed |
| `error_message` | Text | Error details from failed sends |
| `create_date` | Datetime | Timestamp of send |
| `create_uid` | Many2one | User who triggered the send |

---

## Error Reference

### UserErrors (shown to user)

| Error Message | Cause | Resolution |
|---|---|---|
| *eSMS credentials are not configured* | Username or password not saved in Settings | Go to Settings → Dialog eSMS and enter credentials |
| *eSMS login failed: ... (errCode: 115)* | Wrong username or password | Check credentials in Settings |
| *eSMS login failed: ... (errCode: 116)* | Account locked after failed attempts | Contact Dialog eSMS support |
| *Could not reach the eSMS server* | Network/connection issue | Check internet connection |
| *eSMS login request timed out* | eSMS server slow/unresponsive | Try again |
| *No valid Sri Lankan mobile numbers were found* | All numbers failed normalisation | Check number formats on contacts |
| *No mobile number found for {name}* | Contact has no phone or SMS mobile field | Add a number on the contact's SMS tab |
| *{name} has opted out of SMS messages* | Contact's Exclude flag is ticked | Untick on the contact's SMS tab if appropriate |
| *No valid mobile numbers found for selected recipients* | No contacts have valid numbers | Check contacts have phone numbers and are not opted out |
| *Please enter a message before sending* | Message field is empty | Write a message |

### Server Log Warnings (not shown to user)

| Log Message | Cause |
|---|---|
| `Dialog eSMS: skipping invalid mobile "..."` | Phone number could not be normalised |
| `Dialog eSMS: no mobile for {name}` | Birthday contact has no phone (cron) |
| `Dialog eSMS: status refresh failed for txn ...` | eSMS status check failed |

---

*End of Functional Documentation*
