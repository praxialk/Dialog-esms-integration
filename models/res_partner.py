from odoo import models, fields, api
from odoo.exceptions import UserError
import logging
from datetime import date

_logger = logging.getLogger(__name__)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ------------------------------------------------------------------ #
    #  New fields added to res.partner                                     #
    # ------------------------------------------------------------------ #

    esms_mobile = fields.Char(
        string='SMS Mobile Number',
        help=(
            'Primary mobile number used for Dialog eSMS campaigns.\n'
            'Accepted formats:\n'
            '  7XXXXXXXX   (9 digits)\n'
            '  07XXXXXXXX  (10 digits)\n'
            '  947XXXXXXXX (11 digits with country code)'
        ),
    )
    esms_opt_out = fields.Boolean(
        string='Exclude from SMS Campaigns',
        default=False,
        help='When ticked, this contact will never receive SMS from any campaign.',
    )
    esms_birthday = fields.Date(
        string='Birthday',
        help='Used by the daily birthday SMS cron job.',
    )

    # ------------------------------------------------------------------ #
    #  One-click Send SMS from partner form                                #
    # ------------------------------------------------------------------ #

    def action_esms_send_sms(self):
        """
        Open the Send SMS wizard pre-filled with this single contact.
        Called by the Smart Button on the partner form.
        """
        self.ensure_one()
        mobile = self.esms_mobile or self.phone
        if not mobile:
            raise UserError(
                f'No mobile number found for {self.name}.\n'
                'Please add a mobile number on the SMS tab first.'
            )
        if self.esms_opt_out:
            raise UserError(
                f'{self.name} has opted out of SMS messages.\n'
                'Untick "Exclude from SMS Campaigns" on the SMS tab to re-enable.'
            )
        return {
            'type':      'ir.actions.act_window',
            'name':      f'Send SMS to {self.name}',
            'res_model': 'esms.sms.wizard',
            'view_mode': 'form',
            'views':     [(False, 'form')],
            'target':    'new',
            'context': {
                'default_recipient_mode': 'selected',
                'default_partner_ids':    [(4, self.id)],
                'default_campaign_name':  f'SMS to {self.name}',
            },
        }

    # ------------------------------------------------------------------ #
    #  Birthday SMS cron (called from scheduled action)                    #
    # ------------------------------------------------------------------ #

    @api.model
    def cron_esms_birthday_sms(self):
        """
        Daily cron job – finds contacts whose birthday is today and
        sends each one the configured birthday SMS template.

        Runs at 08:00 AM server time (configured in scheduled_actions.xml).
        """
        today        = date.today()
        icp          = self.env['ir.config_parameter'].sudo()
        template     = icp.get_param(
            'esms.birthday_message',
            'Happy Birthday {name}! Wishing you a wonderful day. - {company}',
        )
        company_name = self.env.company.name
        payment_method = int(icp.get_param('esms.payment_method', '0'))

        # Find partners with a birthday today and no opt-out
        all_partners = self.search([
            ('esms_birthday', '!=', False),
            ('esms_opt_out', '=', False),
        ])
        birthday_partners = all_partners.filtered(
            lambda p: (
                p.esms_birthday.month == today.month
                and p.esms_birthday.day == today.day
            )
        )

        if not birthday_partners:
            _logger.info(
                'Dialog eSMS Birthday Cron: no birthdays today (%s)', today
            )
            return

        _logger.info(
            'Dialog eSMS Birthday Cron: %d birthday(s) on %s',
            len(birthday_partners), today,
        )

        api       = self.env['esms.api']
        Log       = self.env['esms.sms.log']
        sent_ok   = 0
        sent_fail = 0

        for partner in birthday_partners:
            mobile = partner.esms_mobile or partner.phone
            if not mobile:
                _logger.warning(
                    'Dialog eSMS Birthday: no mobile for %s (id=%s)',
                    partner.name, partner.id,
                )
                continue

            message = template.format(
                name=partner.name or 'Valued Customer',
                company=company_name,
            )

            try:
                result = api.send_sms(
                    mobile_numbers=[mobile],
                    message=message,
                    payment_method=payment_method,
                )
                is_success = result.get('status') == 'success'
                Log.create({
                    'campaign_name':   f'Birthday – {partner.name} ({today})',
                    'message':         message,
                    'recipient_count': 1 if is_success else 0,
                    'campaign_id':     str(result.get('campaignId') or ''),
                    'transaction_id':  str(result.get('transaction_id') or ''),
                    'campaign_cost':   float(result.get('campaignCost') or 0),
                    'wallet_balance':  float(result.get('walletBalance') or 0),
                    'payment_method':  str(payment_method),
                    'status':          'success' if is_success else 'failed',
                    'error_message':   result.get('comment', ''),
                })
                if is_success:
                    sent_ok += 1
                else:
                    sent_fail += 1

            except Exception as exc:
                sent_fail += 1
                _logger.error(
                    'Dialog eSMS Birthday: failed for %s – %s',
                    partner.name, exc,
                )
                Log.create({
                    'campaign_name':  f'Birthday – {partner.name} ({today})',
                    'message':        message,
                    'recipient_count': 0,
                    'payment_method': str(payment_method),
                    'status':         'failed',
                    'error_message':  str(exc),
                })

        _logger.info(
            'Dialog eSMS Birthday Cron: finished – %d sent, %d failed (%s)',
            sent_ok, sent_fail, today,
        )
