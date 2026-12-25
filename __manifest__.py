# -*- coding: utf-8 -*-
{
    'name': 'Masar Purchase Approval',
    'version': '20.0.1.0.0',
    'category': 'Supply Chain/Purchase',
    'summary': 'Purchase requisitions with a configurable multi-level approval workflow',
    'description': """
Masar Purchase Approval
=======================

Purchase requisitions with a configurable, multi-level approval workflow, on top
of the standard Purchase app.

* Requisition document with product lines, estimated costs and a suggested vendor.
* Approval matrix configured by amount range, approver group and level order.
* Approval steps are snapshotted when a requisition is submitted, so editing a
  rule later never rewrites the history of a requisition already in flight.
* Segregation of duties: a requester cannot approve their own requisition unless
  the matching rule explicitly allows it.
* Chatter tracking, three mail templates (submitted / approved / rejected) and a
  printable PDF requisition.
* One click from an approved requisition to a draft request for quotation.

Author: Gamal Ahmed - https://gamal-iota.vercel.app
    """,
    'author': 'Gamal Ahmed',
    'website': 'https://gamal-iota.vercel.app',
    'license': 'LGPL-3',
    'depends': ['purchase'],
    'data': [
        'security/masar_security.xml',
        'security/ir.access.csv',
        'data/ir_sequence_data.xml',
        'data/masar_approval_rule_data.xml',
        'data/mail_templates.xml',
        'wizard/masar_approval_action_wizard_views.xml',
        'views/masar_purchase_requisition_views.xml',
        'views/masar_approval_rule_views.xml',
        'report/masar_requisition_report.xml',
        'views/masar_menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
