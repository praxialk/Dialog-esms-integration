{
    'name': 'Dialog eSMS Integration',
    'version': '19.0.1.0.0',
    'category': 'Marketing/SMS',
    'summary': 'Send SMS via Dialog eSMS API – bulk campaigns & scheduled birthday messages',
    'description': """
        Integrates Odoo 19 with Dialog eSMS API (e-sms.dialog.lk).

        Features:
        ─────────
        • Send bulk SMS to any customer segment in one click
        • Scheduled Happy Birthday SMS via cron job
        • Token auto-refresh (12-hour expiry handled automatically)
        • Delivery status tracking per campaign
        • Payment method selection (wallet / package)
        • Per-contact SMS opt-out flag
        • Live recipient count preview before sending
    """,
    "author": "Pravinda Liyanage",
    "website": "https://github.com/pravindaliyanage",
    'depends': ['base', 'contacts', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'views/esms_config_views.xml',
        'views/send_sms_wizard_views.xml',
        'views/esms_log_views.xml',
        'views/res_partner_views.xml',
        'views/menus.xml',
        'data/scheduled_actions.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
    'license': 'LGPL-3',
    'images': ['static/description/banner.png'],
}
