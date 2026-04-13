import requests
import logging
import random
from datetime import datetime, timedelta

from odoo import models, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

LOGIN_URL  = 'https://esms.dialog.lk/api/v2/user/login'
SEND_URL   = 'https://e-sms.dialog.lk/api/v2/sms'
STATUS_URL = 'https://e-sms.dialog.lk/api/v2/sms/check-transaction'

# eSMS API tested limit per batch
BATCH_SIZE = 1000


class ESMSApi(models.AbstractModel):
    """
    Stateless helper model – call via self.env['esms.api'].method()

    Responsibilities:
      - Manage authentication tokens (auto-refresh on expiry)
      - Send SMS via POST request
      - Check campaign delivery status
    """
    _name = 'esms.api'
    _description = 'Dialog eSMS API Helper'

    # ------------------------------------------------------------------ #
    #  Config parameter helpers                                            #
    # ------------------------------------------------------------------ #

    def _get_param(self, key, default=False):
        return self.env['ir.config_parameter'].sudo().get_param(key, default)

    def _set_param(self, key, value):
        self.env['ir.config_parameter'].sudo().set_param(key, str(value))

    # ------------------------------------------------------------------ #
    #  Token management                                                    #
    # ------------------------------------------------------------------ #

    def _token_is_valid(self):
        """
        Return True when the stored JWT token still has more than
        5 minutes of life remaining.
        """
        expiry_str = self._get_param('esms.token_expiry')
        if not expiry_str:
            return False
        try:
            expiry = datetime.fromisoformat(expiry_str)
            return datetime.utcnow() < expiry - timedelta(minutes=5)
        except Exception:
            return False

    def _get_valid_token(self):
        """Return a usable Bearer token, refreshing automatically if needed."""
        if self._token_is_valid():
            return self._get_param('esms.token')
        return self._refresh_token()

    def _refresh_token(self):
        """
        POST credentials to eSMS login endpoint and persist the new token.
        Raises UserError when credentials are missing or the login fails.
        """
        username = self._get_param('esms.username')
        password = self._get_param('esms.password')

        if not username or not password:
            raise UserError(
                'eSMS credentials are not configured.\n'
                'Go to Settings → General Settings → Dialog eSMS and enter '
                'your username and password.'
            )

        try:
            resp = requests.post(
                LOGIN_URL,
                json={'username': username, 'password': password},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.exceptions.ConnectionError:
            raise UserError(
                'Could not reach the eSMS server. '
                'Please check your internet connection.'
            )
        except requests.exceptions.Timeout:
            raise UserError('eSMS login request timed out. Please try again.')
        except requests.RequestException as exc:
            raise UserError(f'eSMS login request failed: {exc}')

        if data.get('status') != 'success':
            err_code = data.get('errCode', '')
            comment  = data.get('comment', 'Unknown error')
            raise UserError(
                f'eSMS login failed: {comment} (errCode: {err_code})\n\n'
                'Common causes:\n'
                '  • Wrong username or password (errCode 115)\n'
                '  • Account locked after too many failed attempts (errCode 116)'
            )

        token   = data['token']
        seconds = int(data.get('expiration') or 43200)   # default 12 h
        expiry  = datetime.utcnow() + timedelta(seconds=seconds)

        self._set_param('esms.token',        token)
        self._set_param('esms.token_expiry', expiry.isoformat())

        # Persist wallet balance shown in settings
        wallet = (data.get('userData') or {}).get('walletBalance', '')
        if wallet:
            self._set_param('esms.wallet_balance', wallet)

        _logger.info('Dialog eSMS: token refreshed, expires %s UTC', expiry)
        return token

    # ------------------------------------------------------------------ #
    #  Utilities                                                           #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _unique_txn_id():
        """
        Generate a unique transaction ID (max 18 digits as per eSMS spec).
        Format: YYMMDDHHmmss + 6 random digits
        """
        ts  = datetime.utcnow().strftime('%y%m%d%H%M%S')
        rnd = str(random.randint(100000, 999999))
        return int(ts + rnd)

    @staticmethod
    def _normalise_mobile(raw: str):
        """
        Convert any Sri Lankan mobile format to the 9-digit format
        required by the eSMS API.

        Accepted input formats:
          7XXXXXXXX   (9 digits)  → returned as-is
          07XXXXXXXX  (10 digits) → strip leading 0
          947XXXXXXXX (11 digits) → strip country code 94

        Returns None when the number cannot be normalised.
        """
        num = str(raw).strip().replace(' ', '').replace('-', '').replace('+', '')

        # Remove country code 94 or 0
        if num.startswith('94') and len(num) == 11:
            num = num[2:]
        elif num.startswith('0') and len(num) == 10:
            num = num[1:]

        if len(num) == 9 and num.isdigit():
            return num

        _logger.warning('Dialog eSMS: skipping invalid mobile "%s"', raw)
        return None

    # ------------------------------------------------------------------ #
    #  Public API                                                          #
    # ------------------------------------------------------------------ #

    def send_sms(
        self,
        mobile_numbers,
        message,
        payment_method=0,
        push_url=None,
        transaction_id=None,
    ):
        """
        Send an SMS campaign to one or more mobile numbers.

        Parameters
        ----------
        mobile_numbers : list[str]
            Raw mobile numbers in any accepted SL format.
        message : str
            SMS body text.
        payment_method : int
            0 = wallet (default), 4 = package.
        push_url : str | None
            Your delivery-report callback URL (optional).
        transaction_id : int | None
            Unique integer; auto-generated when not supplied.

        Returns
        -------
        dict
            Keys: status, comment, campaignId, campaignCost,
                  walletBalance, errCode, transaction_id
        """
        if not mobile_numbers:
            raise UserError('No mobile numbers supplied to send_sms().')

        # Normalise numbers
        msisdn_list = []
        for raw in mobile_numbers:
            clean = self._normalise_mobile(raw)
            if clean:
                msisdn_list.append({'mobile': clean})

        if not msisdn_list:
            raise UserError(
                'No valid Sri Lankan mobile numbers were found after normalisation.\n'
                'Accepted formats: 7XXXXXXXX, 07XXXXXXXX, 947XXXXXXXX'
            )

        token = self._get_valid_token()
        txn   = transaction_id or self._unique_txn_id()

        payload = {
            'msisdn':         msisdn_list,
            'message':        message,
            'transaction_id': txn,
            'payment_method': payment_method,
        }
        if push_url:
            payload['push_notification_url'] = push_url

        def _do_send(tok):
            return requests.post(
                SEND_URL,
                json=payload,
                headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
                timeout=30,
            )

        try:
            resp = _do_send(token)
            if resp.status_code == 401:
                # Token may have expired — force refresh and retry once
                token = self._refresh_token()
                resp = _do_send(token)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            raise UserError(f'eSMS send request failed: {exc}')

        result_data = data.get('data') or {}
        return {
            'status':         data.get('status'),
            'comment':        data.get('comment'),
            'campaignId':     result_data.get('campaignId'),
            'campaignCost':   result_data.get('campaignCost'),
            'walletBalance':  result_data.get('walletBalance'),
            'errCode':        data.get('errCode'),
            'transaction_id': txn,
        }

    def check_campaign_status(self, transaction_id):
        """
        Query eSMS for the delivery status of a previously sent campaign.

        Parameters
        ----------
        transaction_id : int | str

        Returns
        -------
        dict  – raw API response from eSMS
        """
        token = self._get_valid_token()

        def _do_check(tok):
            return requests.post(
                STATUS_URL,
                json={'transaction_id': int(transaction_id)},
                headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
                timeout=15,
            )

        try:
            resp = _do_check(token)
            if resp.status_code == 401:
                # Token expired — force refresh and retry once
                token = self._refresh_token()
                resp = _do_check(token)
            if resp.status_code == 401:
                raise UserError(
                    f'eSMS status check returned 401 Unauthorized for transaction {transaction_id}.\n\n'
                    'This usually means the transaction was never successfully created on eSMS '
                    '(e.g. the original send failed due to an unapproved Sender ID).\n'
                    'No delivery status is available for this campaign.'
                )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise UserError(f'eSMS status check failed: {exc}')

    def test_connection(self):
        """
        Force a token refresh to validate credentials.
        Returns the new token string.
        """
        return self._refresh_token()
