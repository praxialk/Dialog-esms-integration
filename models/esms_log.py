from odoo import models, fields, api
import logging

_logger = logging.getLogger(__name__)


class ESMSLog(models.Model):
    _name        = 'esms.sms.log'
    _description = 'Dialog eSMS Campaign Log'
    _order       = 'create_date desc'
    _rec_name    = 'campaign_name'

    # ------------------------------------------------------------------ #
    #  Fields                                                              #
    # ------------------------------------------------------------------ #

    campaign_name   = fields.Char(
        string='Campaign / Description',
        required=True,
    )
    message         = fields.Text(
        string='Message Body',
        readonly=True,
    )
    recipient_count = fields.Integer(
        string='Recipients Sent',
        readonly=True,
    )

    # eSMS references
    campaign_id     = fields.Char(string='eSMS Campaign ID', readonly=True)
    transaction_id  = fields.Char(string='Transaction ID',   readonly=True)
    campaign_cost   = fields.Float(string='Cost (LKR)',       readonly=True, digits=(10, 2))
    wallet_balance  = fields.Float(string='Wallet Balance After (LKR)', readonly=True, digits=(10, 2))

    # Sending details
    payment_method  = fields.Selection(
        selection=[('0', 'Wallet'), ('4', 'Package')],
        string='Payment Method',
        readonly=True,
    )
    push_url        = fields.Char(string='Delivery Report URL', readonly=True)

    # Status
    status = fields.Selection(
        selection=[
            ('success', 'Success'),
            ('failed',  'Failed'),
            ('pending', 'Pending'),
        ],
        string='Status',
        default='pending',
        required=True,
    )
    campaign_status = fields.Char(
        string='Delivery Status',
        readonly=True,
        help='pending / running / completed – pulled from eSMS',
    )
    error_message   = fields.Text(string='Error / Comment', readonly=True)

    # Audit
    create_date = fields.Datetime(string='Sent On',  readonly=True)
    create_uid  = fields.Many2one('res.users', string='Sent By', readonly=True)

    # ------------------------------------------------------------------ #
    #  Actions                                                             #
    # ------------------------------------------------------------------ #

    def action_refresh_status(self):
        """Pull latest delivery status from eSMS for each selected log record."""
        api = self.env['esms.api']
        for rec in self:
            if not rec.transaction_id:
                continue
            try:
                result    = api.check_campaign_status(rec.transaction_id)
                camp_data = result.get('data') or {}
                new_status = camp_data.get('campaignStatus') or camp_data.get('campaign_status') or camp_data.get('campaign status') or ''
                _logger.info('Dialog eSMS: raw status response for txn %s: %s', rec.transaction_id, result)
                rec.write({
                    'campaign_status': new_status,
                    'status': 'success' if result.get('status') == 'success' else rec.status,
                })
                _logger.info(
                    'Dialog eSMS: refreshed status for txn %s → %s',
                    rec.transaction_id, new_status,
                )
            except Exception as exc:
                rec.write({'error_message': str(exc)})
                _logger.warning(
                    'Dialog eSMS: status refresh failed for txn %s – %s',
                    rec.transaction_id, exc,
                )

    def action_view_log(self):
        """Open this log record in a form view."""
        self.ensure_one()
        return {
            'type':      'ir.actions.act_window',
            'res_model': 'esms.sms.log',
            'res_id':    self.id,
            'view_mode': 'form',
            'views':     [(False, 'form')],
            'target':    'current',
        }
