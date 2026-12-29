# Masar Purchase Approval

Purchase requisitions with a configurable, multi-level approval workflow for **Odoo 20**.

![Purchase requisition waiting for approval](docs/screenshots/02-requisition-1-waiting-approval.png)

## In two minutes

Standard Odoo starts the purchase process at a vendor and a price. It does not model what
happens before that: one person asking to buy something, and somebody else agreeing to pay
for it. This module adds that first half as a proper document, then hands the approved
result to the standard Purchase app.

A requester fills a requisition, submits it, and the document walks through an approval
matrix built from the company's own rules. Each level has an approver group. The document
cannot be edited while it is in flight. When the last level approves, one click turns the
requisition into a draft request for quotation with the same lines, quantities, prices and
suggested vendor.

Everything the module needs is in this repository. It depends only on the standard
`purchase` module, uses no paid dependency and no external service.

## The flow, with screenshots

Every screenshot below comes from one running Odoo 20 instance with two requisitions raised
by the same requester. The first document runs the whole way through; the second is rejected
at the top level.

**1. A requisition, as the requester leaves it.** `REQ/2026/00001`: eight laptops and eight
docking stations from Delta Office Systems, 18,680 in total, still in draft.

![Draft requisition](docs/screenshots/01-requisition-1-created.png)

**2. Submitted.** The same document, now waiting for approval. The matrix has produced two
steps for this amount, the chatter shows the notification that went to the first approver,
and the header offers only Cancel, because the document cannot be edited while it is in
flight.

![Waiting for approval](docs/screenshots/02-requisition-1-waiting-approval.png)

**3. The approval steps it generated.** Level 10 for the Approver group, level 20 for the
Requisition Manager because the total is above 10,000. Both pending, each carrying the rule
it came from.

![Approval steps](docs/screenshots/03-requisition-1-approval-steps.png)

**4. Approving at level 10.** Karim Fathy, the approver, gets a one-field dialog: the
decision and a comment.

![Approve dialog](docs/screenshots/04-requisition-1-approve-dialog.png)

**5. Approved.** Both levels said yes. The chatter records who approved at which level, the
requester gets a mail, and the button that turns the requisition into an RFQ appears.

![Approved requisition](docs/screenshots/05-requisition-1-approved.png)

**6. The request for quotation it produced.** `P00001`, from the same requisition: same two
lines, same quantities, same prices, same vendor, same total. The breadcrumb shows where it
came from.

![Request for quotation](docs/screenshots/06-requisition-1-rfq.png)

**7. The link back.** The RFQ's `Source` field is the requisition that created it.

![RFQ source document](docs/screenshots/07-requisition-1-rfq-source.png)

**8. A rejection, at the top level.** `REQ/2026/00002`, six standing desks. Level 10 approved
it; level 20 rejected it with a reason, which is kept on the step, on the document and in the
mail to the requester.

![Rejected requisition](docs/screenshots/08-requisition-2-rejected.png)

**9. Both documents together.** One turned into an RFQ, one rejected, in the same list.

![Requisition list](docs/screenshots/09-requisition-list-both.png)

**10. The matrix itself.** Editable in the UI: amount range, approver group, level order, and
whether the requester may approve their own document at that level.

![Approval rules](docs/screenshots/10-approval-matrix.png)

## What it adds to a standard Odoo 20 install

| | |
|---|---|
| New menu | **Purchase > Requisitions** (list, form, search, graph, configuration) |
| New documents | Purchase requisition, requisition line, approval step, approval rule |
| New groups | Requester, Approver, Requisition Manager (shown under *Purchase Requisitions* on the user form) |
| Data | `REQ/YYYY/NNNNN` sequence, two default approval rules, three mail templates, one QWeb PDF report |
| Dependency | `purchase` only |

## How the approval matrix works

A rule applies when the requisition's estimated total is at least `min_amount` and, if
`max_amount` is set, at most `max_amount` (`0` means no upper limit). **Every** matching
rule becomes one approval step, ordered by `sequence`: the lowest number is the first
approver.

The default data gives any requisition one approval by the *Approver* group, plus a second
approval by the *Requisition Manager* above 10,000.

Two details that matter in practice:

- **Steps are snapshotted when the document is submitted.** Each step keeps the rule it came
  from, so editing the matrix later never rewrites the history of a document already in
  flight.
- **Segregation of duties.** A requester cannot approve their own requisition unless the
  matching rule explicitly allows it. A rejection ends the workflow and stores the reason;
  the requester can correct the document, reset it to draft and submit again.

## Architecture

### Models (`models/`, 4 models)

| Model | Role |
|---|---|
| `masar.purchase.requisition` | The document. Workflow state, amounts, approval steps, RFQ link, mail thread. |
| `masar.purchase.requisition.line` | Product, description, quantity, unit of measure, estimated price, subtotal. |
| `masar.purchase.approval` | One approval step per level, with the rule it came from, the decision, the user, the date and the comment. This is the audit trail. |
| `masar.approval.rule` | One level of the matrix: amount range, approver group, order, self-approval flag. |

ORM work in the module: stored computed amounts chained through line subtotals, non-stored
computes for the current step and for who may approve, `@api.constrains` on dates and
quantities, an `@api.onchange` that fills the description, unit and cost from the product,
`@api.model_create_multi` with an `ir.sequence`, a `write` guard that locks a submitted
document, an `unlink` guard, and `action_create_rfq`, which builds a real `purchase.order`.

### Groups and access (`security/`)

Three groups under one privilege: **Requester** (create and follow own documents, implies
Purchase User so an approved requisition can become an RFQ), **Approver**, **Requisition
Manager**. Access is declared the Odoo 20 way: `security/ir.access.csv` with an `operation`
string and a `domain` per row. A plain requester reads their own drafts and any submitted
document, deletes only their own drafts, and the manager sees everything; three global rows
carry the multi-company restriction.

### Wizard (`wizard/`)

`masar.approval.action.wizard` is a `TransientModel` opened in a dialog from the form. It
collects the decision (approve or reject) and a comment, and a rejection without a comment
is refused.

### Mail templates (`data/mail_templates.xml`)

Three templates on the requisition model: *submitted* (to the approvers of the current
level, recipients computed from the approver group), *approved* and *rejected* (to the
requester). They are queued with `force_send=False`, so they work without an outgoing mail
server, and the chatter notification is delivered inside Odoo either way.

### QWeb report (`report/`)

A printable PDF requisition: company header, requester, dates, line table, estimated total,
justification and the full approval log. Bound to the form through `binding_model_id`, so it
appears in the Print menu.

### Tests (`tests/test_requisition_flow.py`)

Ten `TransactionCase` tests: sequence and totals, the date constraint, one-level and
two-level approvals, blocked self-approval, rejection and reset, submission without a
matching rule, the edit lock, and the conversion to an RFQ. They pass on the instance
described below.

```bash
odoo -c /etc/odoo/odoo.conf -d YOUR_DB -u masar_purchase_approval \
     --test-tags /masar_purchase_approval --stop-after-init
```

## Docs assistant (RAG)

`rag/` is a companion service that answers questions about this module's
documents - the approval matrix, the workflow, the groups - and shows the
passages each answer came from. It chunks the README, the views and the data
files, embeds them with a local model, stores the vectors in PostgreSQL with
pgvector, and retrieves with a fusion of vector search and full-text search.
It does not touch the Odoo module or its tests.

```bash
docker compose up -d db rag
curl -X POST localhost:8070/reindex   # first run, or after editing a document
open http://localhost:8070            # ask: "Who approves a requisition for 18,000?"
```

It runs with no API key: answers are built from the retrieved passages, each
one tagged with its source. Set `ANSWER_MODE=llm` and `OPENAI_API_KEY` to have a
model phrase the same passages instead. Details and configuration: `rag/README.md`.

## Install

### Docker (nothing installed on your machine)

Run from the folder that contains this repository:

```bash
docker network create odoo-net

docker run -d --name odoo-db --network odoo-net \
  -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres \
  postgres:16

docker run -d --name odoo --network odoo-net -p 8069:8069 \
  -e HOST=odoo-db -e USER=odoo -e PASSWORD=odoo \
  -v odoo-data:/var/lib/odoo \
  -v "$(pwd)":/mnt/extra-addons/masar_purchase_approval \
  odoo:20
```

Or `docker compose up -d` with the included `docker-compose.yml`.

Open <http://localhost:8069>, create a database, turn on **Developer mode**
(Settings > General Settings, bottom), then **Apps > Update Apps List** and install
**Masar Purchase Approval**.

### Existing Odoo 20 installation

```bash
cp -r masar_purchase_approval /path/to/your/addons/
odoo -c /etc/odoo/odoo.conf -d YOUR_DB -i masar_purchase_approval --stop-after-init
```

### Try it in five minutes

1. Settings > Users: set **Purchase Requisitions** to *Requisition Manager* for your user.
2. Purchase > Requisitions > Purchase Requisitions > **New**.
3. Pick a vendor, add a line, press **Submit for Approval**.
4. Open the **Approval Steps** tab, then **Approve**.
5. Press **Create RFQ**.

## Compatibility and what has been verified

- Odoo **20.0** Community, Python 3.12, PostgreSQL 17.
- Written against the Odoo 20 source, not against older documentation. Three things changed
  in 20.0 and this module uses the new form: access rights are `ir.access` rows with an
  `operation` string and a domain (`ir.model.access` and `ir.rule` no longer exist),
  `res.users.groups_id` is `group_ids`, and `purchase.order.line` uses `uom_id`.
- The screenshots above were taken on a live Odoo 20 instance running this module: install,
  submit, approve and convert to RFQ all ran there, and the test suite passed there
  (10 tests, 0 failed, 0 errors).
- Every view architecture in the module is validated against the Odoo 20 RelaxNG schemas
  (`base/rng/*.rng`), which is the check the server performs at install time.

## License

LGPL-3.0, the same license Odoo uses for community modules. See `LICENSE`.
