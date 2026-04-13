from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

BATCH_SIZE = 1000   # eSMS tested limit per single API call


class ESMSSendWizard(models.TransientModel):
    _name        = 'esms.sms.wizard'
    _description = 'Dialog eSMS – Send SMS Campaign Wizard'

    # ------------------------------------------------------------------ #
    #  Campaign identity                                                   #
    # ------------------------------------------------------------------ #

    campaign_name = fields.Char(
        string='Campaign Name',
        required=True,
        default='New SMS Campaign',
        help='Internal label – appears in Campaign Logs.',
    )

    # ------------------------------------------------------------------ #
    #  Recipient selection                                                 #
    # ------------------------------------------------------------------ #

    recipient_mode = fields.Selection(
        selection=[
            ('selected',      'Selected Contacts'),
            ('all_contacts',  'All Contacts'),
            ('all',           'All Active Customers'),
            ('category',      'By Contact Tag'),
            ('country',       'By Country'),
        ],
        string='Send To',
        required=True,
        default='selected',
    )
    partner_ids = fields.Many2many(
        comodel_name='res.partner',
        string='Selected Contacts',
    )
    partner_category_ids = fields.Many2many(
        comodel_name='res.partner.category',
        relation='esms_sms_wiz_categ_rel',
        string='Contact Tags',
    )
    country_id = fields.Many2one(
        comodel_name='res.country',
        string='Country',
    )

    # ------------------------------------------------------------------ #
    #  Message                                                             #
    # ------------------------------------------------------------------ #

    message = fields.Text(
        string='Message',
        required=True,
        help=(
            'SMS text to send.\n'
            'Available variables:\n'
            '  {name}    → replaced with each contact\'s name\n'
            '  {company} → replaced with your company name\n\n'
            '160 characters = 1 SMS credit per recipient.\n'
            '161–320 characters = 2 credits. 321–480 = 3 credits.'
        ),
    )
    char_count = fields.Integer(
        string='Characters',
        compute='_compute_char_count',
    )
    sms_parts = fields.Integer(
        string='SMS Parts',
        compute='_compute_char_count',
    )
    personalise = fields.Boolean(
        string='Personalise with {name}',
        default=False,
        help=(
            'When enabled, {name} in your message is replaced with each '
            'contact\'s name. Messages are sent one-by-one (slower but personal).\n'
            'When disabled, one bulk request is sent for all numbers (faster).'
        ),
    )

    # ------------------------------------------------------------------ #
    #  Sending options                                                     #
    # ------------------------------------------------------------------ #

    payment_method = fields.Selection(
        selection=[('0', 'Wallet'), ('4', 'Package')],
        string='Payment Method',
        required=True,
        default='0',
    )
    push_notification_url = fields.Char(
        string='Delivery Report URL',
        help='Optional. Your server endpoint that receives delivery status callbacks from eSMS.',
    )

    # ------------------------------------------------------------------ #
    #  Preview (computed, not stored)                                      #
    # ------------------------------------------------------------------ #

    estimated_recipients = fields.Integer(
        string='Estimated Recipients',
        compute='_compute_preview',
    )
    preview_numbers = fields.Char(
        string='First 5 Numbers',
        compute='_compute_preview',
    )

    # ------------------------------------------------------------------ #
    #  Computed fields                                                     #
    # ------------------------------------------------------------------ #

    @api.depends('message')
    def _compute_char_count(self):
        for rec in self:
            length = len(rec.message or '')
            rec.char_count = length
            if length == 0:
                rec.sms_parts = 0
            elif length <= 160:
                rec.sms_parts = 1
            elif length <= 320:
                rec.sms_parts = 2
            elif length <= 480:
                rec.sms_parts = 3
            else:
                rec.sms_parts = (length // 160) + (1 if length % 160 else 0)

    @api.depends('recipient_mode', 'partner_ids', 'partner_category_ids', 'country_id')
    def _compute_preview(self):
        for rec in self:
            try:
                partners = rec._resolve_partners()
                mobiles  = rec._extract_mobiles(partners)
                rec.estimated_recipients = len(mobiles)
                preview = mobiles[:5]
                rec.preview_numbers = (
                    ', '.join(preview) + (' …' if len(mobiles) > 5 else '')
                    if preview else 'No valid numbers found'
                )
            except Exception:
                rec.estimated_recipients = 0
                rec.preview_numbers      = 'Select recipients to preview'

    # ------------------------------------------------------------------ #
    #  Default values from ir.config_parameter                            #
    # ------------------------------------------------------------------ #

    @api.model
    def default_get(self, fields_list):
        res  = super().default_get(fields_list)
        icp  = self.env['ir.config_parameter'].sudo()
        res.setdefault('payment_method',  icp.get_param('esms.payment_method', '0'))
        return res

    # ------------------------------------------------------------------ #
    #  Private helpers                                                     #
    # ------------------------------------------------------------------ #

    def _resolve_partners(self):
        """
        Return a res.partner recordset based on the chosen recipient_mode.
        Opt-out contacts are always excluded.
        """
        base_domain = [('esms_opt_out', '=', False)]

        if self.recipient_mode == 'selected':
            return self.partner_ids.filtered(lambda p: not p.esms_opt_out)

        elif self.recipient_mode == 'all_contacts':
            return self.env['res.partner'].search(
                base_domain + [('active', '=', True)]
            )

        elif self.recipient_mode == 'all':
            return self.env['res.partner'].search(
                base_domain + [('customer_rank', '>', 0), ('active', '=', True)]
            )

        elif self.recipient_mode == 'category':
            if not self.partner_category_ids:
                return self.env['res.partner']
            return self.env['res.partner'].search(
                base_domain + [('category_id', 'in', self.partner_category_ids.ids)]
            )

        elif self.recipient_mode == 'country':
            if not self.country_id:
                return self.env['res.partner']
            return self.env['res.partner'].search(
                base_domain + [('country_id', '=', self.country_id.id)]
            )

        return self.env['res.partner']

    @staticmethod
    def _extract_mobiles(partners):
        """
        Build a deduplicated list of raw mobile strings from a partner recordset.
        Priority: esms_mobile → phone
        """
        seen   = set()
        result = []
        for p in partners:
            mobile = p.esms_mobile or p.phone
            if mobile and mobile not in seen:
                seen.add(mobile)
                result.append(mobile)
        return result

    def _build_partner_name_map(self, partners):
        """
        Return {raw_mobile: partner_name} for personalisation.
        """
        mapping = {}
        for p in partners:
            mobile = p.esms_mobile or p.phone
            if mobile and mobile not in mapping:
                mapping[mobile] = p.name or 'Valued Customer'
        return mapping

    # ------------------------------------------------------------------ #
    #  Main send action                                                    #
    # ------------------------------------------------------------------ #

    def action_send(self):
        """
        Validate inputs, send the SMS campaign via esms.api,
        create a log record, and return a notification.
        """
        self.ensure_one()

        if not self.message:
            raise UserError('Please enter a message before sending.')

        partners = self._resolve_partners()
        mobiles  = self._extract_mobiles(partners)

        if not mobiles:
            raise UserError(
                'No valid mobile numbers found for the selected recipients.\n\n'
                'Please check that:\n'
                '  • Contacts have a mobile/phone number filled in\n'
                '  • Contacts do not have "Exclude from SMS Campaigns" ticked\n'
                '  • You have selected at least one recipient'
            )

        api          = self.env['esms.api']
        company_name = self.env.company.name
        pay_method   = int(self.payment_method)
        push_url     = self.push_notification_url or None

        total_sent  = 0
        last_result = {}
        errors      = []

        # ── Personalised: one API call per contact ─────────────────────
        if self.personalise:
            name_map = self._build_partner_name_map(partners)
            for mobile in mobiles:
                name    = name_map.get(mobile, 'Valued Customer')
                message = (
                    self.message
                    .replace('{name}', name)
                    .replace('{company}', company_name)
                )
                try:
                    result = api.send_sms(
                        mobile_numbers=[mobile],
                        message=message,
                        payment_method=pay_method,
                        push_url=push_url,
                    )
                    if result.get('status') == 'success':
                        total_sent += 1
                    else:
                        errors.append(f"{mobile}: {result.get('comment')}")
                    last_result = result
                except Exception as exc:
                    errors.append(f"{mobile}: {exc}")

        # ── Bulk: batches of 1000 – single message to all ──────────────
        else:
            message = (
                self.message
                .replace('{company}', company_name)
            )
            for i in range(0, len(mobiles), BATCH_SIZE):
                batch = mobiles[i:i + BATCH_SIZE]
                try:
                    result = api.send_sms(
                        mobile_numbers=batch,
                        message=message,
                        payment_method=pay_method,
                        push_url=push_url,
                    )
                    if result.get('status') == 'success':
                        total_sent += len(batch)
                    else:
                        errors.append(result.get('comment', 'Unknown error'))
                    last_result = result
                except Exception as exc:
                    errors.append(str(exc))

        # ── Write campaign log ─────────────────────────────────────────
        log = self.env['esms.sms.log'].create({
            'campaign_name':   self.campaign_name,
            'message':         self.message,
            'recipient_count': total_sent,
            'campaign_id':     str(last_result.get('campaignId')    or ''),
            'transaction_id':  str(last_result.get('transaction_id') or ''),
            'campaign_cost':   float(last_result.get('campaignCost')  or 0),
            'wallet_balance':  float(last_result.get('walletBalance') or 0),
            'payment_method':  self.payment_method,
            'push_url':        self.push_notification_url or '',
            'status':          'success' if total_sent > 0 else 'failed',
            'error_message':   '\n'.join(errors) if errors else '',
        })

        # ── Build notification message ─────────────────────────────────
        if total_sent == 0 and errors:
            notif_type = 'danger'
            notif_msg  = (
                f'All {len(mobiles)} sends failed.\n'
                f'First error: {errors[0]}'
            )
        elif errors:
            notif_type = 'warning'
            notif_msg  = (
                f'{total_sent} of {len(mobiles)} messages sent. '
                f'{len(errors)} failed. Check Campaign Logs for details.'
            )
        else:
            camp_id = last_result.get('campaignId', 'N/A')
            balance = last_result.get('walletBalance', 'N/A')
            notif_type = 'success'
            notif_msg  = (
                f'{total_sent} messages sent successfully!\n'
                f'Campaign ID: {camp_id} | '
                f'Wallet balance: LKR {balance}'
            )

        return {
            'type':   'ir.actions.client',
            'tag':    'display_notification',
            'params': {
                'title':   'Dialog eSMS Campaign',
                'message': notif_msg,
                'type':    notif_type,
                'sticky':  True,
                'next': {
                    'type':      'ir.actions.act_window',
                    'res_model': 'esms.sms.log',
                    'res_id':    log.id,
                    'view_mode': 'form',
                    'views':     [(False, 'form')],
                    'target':    'current',
                },
            },
        }
