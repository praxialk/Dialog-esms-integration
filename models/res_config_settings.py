from odoo import models, fields, api
from odoo.exceptions import UserError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # ------------------------------------------------------------------ #
    #  eSMS Credential fields                                              #
    # ------------------------------------------------------------------ #

    esms_username = fields.Char(
        string='eSMS Username',
        config_parameter='esms.username',
        help='Your eSMS username (usually your mobile number: 947XXXXXXXX).',
    )
    esms_password = fields.Char(
        string='eSMS Password',
        config_parameter='esms.password',
    )
    esms_payment_method = fields.Selection(
        selection=[('0', 'Wallet'), ('4', 'Package')],
        string='Default Payment Method',
        config_parameter='esms.payment_method',
        default='0',
    )

    # ------------------------------------------------------------------ #
    #  Birthday SMS template                                               #
    # ------------------------------------------------------------------ #

    esms_birthday_message = fields.Char(
        string='Birthday SMS Template',
        config_parameter='esms.birthday_message',
        default='Happy Birthday {name}! Wishing you a wonderful day. - {company}',
        help=(
            'Template used by the daily birthday cron job.\n'
            'Available variables:\n'
            '  {name}    → replaced with contact\'s name\n'
            '  {company} → replaced with your company name'
        ),
    )

    # ------------------------------------------------------------------ #
    #  Read-only info fields (computed, not stored)                        #
    # ------------------------------------------------------------------ #

    esms_wallet_balance = fields.Char(
        string='Last Known Wallet Balance (LKR)',
        compute='_compute_wallet_balance',
    )

    @api.depends('esms_username')
    def _compute_wallet_balance(self):
        balance = self.env['ir.config_parameter'].sudo().get_param(
            'esms.wallet_balance', 'Not yet fetched'
        )
        for rec in self:
            rec.esms_wallet_balance = str(balance)

    # ------------------------------------------------------------------ #
    #  Button actions                                                      #
    # ------------------------------------------------------------------ #

    def action_run_birthday_sms_now(self):
        """Manually trigger the birthday SMS cron — sends to today's birthdays immediately."""
        self.env['res.partner'].cron_esms_birthday_sms()
        return {
            'type':   'ir.actions.client',
            'tag':    'display_notification',
            'params': {
                'title':   'Birthday SMS Triggered',
                'message': 'Birthday SMS job has run. Check Campaign Logs for results.',
                'type':    'success',
                'sticky':  False,
            },
        }

    def action_test_esms_connection(self):
        """Validate credentials by forcing a token refresh."""
        try:
            self.env['esms.api'].test_connection()
            balance = self.env['ir.config_parameter'].sudo().get_param(
                'esms.wallet_balance', 'N/A'
            )
            return {
                'type':   'ir.actions.client',
                'tag':    'display_notification',
                'params': {
                    'title':   '✅ Connection Successful',
                    'message': (
                        f'Your eSMS credentials are valid. '
                        f'Wallet balance: LKR {balance}'
                    ),
                    'type':    'success',
                    'sticky':  False,
                },
            }
        except UserError as exc:
            return {
                'type':   'ir.actions.client',
                'tag':    'display_notification',
                'params': {
                    'title':   '❌ Connection Failed',
                    'message': str(exc),
                    'type':    'danger',
                    'sticky':  True,
                },
            }
