from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .administration_utils import DEFAULT_TZ, local_to_utc, utc_to_local

ALERT_MARGIN_PARAM = 'cs_medical_care.administration_alert_margin'
DEFAULT_ALERT_MARGIN_MINUTES = 60
ALERT_GROUP_XMLID = 'cs_piai.group_cs_medical'


class MedicalAdministration(models.Model):
    """One scheduled dose of a medication for a resident: the daily administration sheet.

    Doses are generated every day from the active pharmacological treatments. Whoever gives
    the medication marks it as given, not given or rejected."""
    _name = 'cs.medical.administration'
    _description = 'Toma de medicación'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'scheduled_datetime, resident_id, id'

    name = fields.Char(string='Toma', compute='_compute_name', store=True)
    resident_id = fields.Many2one(
        'cs.resident', string='Residente', required=True, index=True, ondelete='cascade')
    treatment_id = fields.Many2one('cs.medical.treatment', string='Tratamiento', ondelete='set null')
    line_id = fields.Many2one('cs.medical.treatment.line', string='Línea de tratamiento', ondelete='set null')
    medication_name = fields.Char(string='Medicamento', required=True)
    dose = fields.Char(string='Dosis')
    route = fields.Selection([
        ('oral', 'Oral'), ('intramuscular', 'Intramuscular'), ('intravenosa', 'Intravenosa'),
        ('subcutanea', 'Subcutánea'), ('topica', 'Tópica'), ('inhalada', 'Inhalada'),
        ('otra', 'Otra'),
    ], string='Vía')
    scheduled_datetime = fields.Datetime(string='Hora prevista', required=True, index=True)
    scheduled_date = fields.Date(
        string='Día', compute='_compute_local_schedule', store=True, index=True,
        help='Día en hora local.')
    slot_id = fields.Many2one(
        'cs.medical.administration.slot', string='Franja', compute='_compute_local_schedule',
        store=True, readonly=True, group_expand='_read_group_slots')
    state = fields.Selection([
        ('pending', 'Pendiente'), ('given', 'Dada'),
        ('not_given', 'No dada'), ('rejected', 'Rechazada'),
    ], string='Estado', default='pending', required=True, tracking=True, index=True)
    actual_datetime = fields.Datetime(string='Hora real', tracking=True)
    given_by_id = fields.Many2one(
        'cs.worker', string='Dada por', tracking=True,
        domain="[('state', '=', 'activo'), ('job_title', 'not in', ['cocinero', 'limpiador', 'administrativo', 'director'])]",
        help='Persona que da (o intenta dar) la medicación. Se elige a mano porque varias personas '
             'comparten usuario.')
    notes = fields.Text(string='Observaciones')
    alerted = fields.Boolean(string='Avisada', default=False, copy=False)
    is_overdue = fields.Boolean(string='Sin marcar', compute='_compute_is_overdue')

    _line_slot_unique = models.Constraint(
        'unique(line_id, scheduled_datetime)', 'Esa toma ya está generada.')

    # ── Computes ──────────────────────────────────────────────────────────────
    @api.model
    def _get_tz(self) -> str:
        # One fixed local timezone: the stored day and slot must not depend on who generates the doses.
        return DEFAULT_TZ

    @api.depends('medication_name', 'resident_id.name', 'scheduled_datetime')
    def _compute_name(self):
        tz = self._get_tz()
        for toma in self:
            when = utc_to_local(toma.scheduled_datetime, tz).strftime('%d/%m %H:%M') if toma.scheduled_datetime else ''
            toma.name = '%s — %s %s' % (toma.resident_id.name or '', toma.medication_name or '', when)

    @api.depends('scheduled_datetime')
    def _compute_local_schedule(self):
        tz = self._get_tz()
        Slot = self.env['cs.medical.administration.slot']
        for toma in self:
            if not toma.scheduled_datetime:
                toma.scheduled_date = False
                toma.slot_id = False
                continue
            local = utc_to_local(toma.scheduled_datetime, tz)
            toma.scheduled_date = local.date()
            toma.slot_id = Slot._slot_for_hour(local.hour + local.minute / 60.0)

    @api.model
    def _read_group_slots(self, slots, domain):
        return slots.search([])

    def _assign_slot(self):
        """Recompute the slot after the client changed the slots."""
        Slot = self.env['cs.medical.administration.slot']
        tz = self._get_tz()
        for toma in self:
            local = utc_to_local(toma.scheduled_datetime, tz)
            toma.slot_id = Slot._slot_for_hour(local.hour + local.minute / 60.0)

    def _compute_is_overdue(self):
        now = fields.Datetime.now()
        margin = self._alert_margin()
        for toma in self:
            toma.is_overdue = toma._is_overdue(now, margin)

    # ── Generation ────────────────────────────────────────────────────────────
    @api.model
    def _generate_for_date(self, day, skip_before=None):
        """Create the doses of ``day`` for every active pharmacological treatment. Idempotent.

        ``skip_before`` (naive UTC) drops the times already past, for generating late in the day."""
        tz = self._get_tz()
        lines = self.env['cs.medical.treatment.line'].search([
            ('is_prn', '=', False),
            ('time_ids', '!=', False),
            ('treatment_id.state', '=', 'active'),
            ('treatment_id.treatment_type', '=', 'farmacologico'),
            ('treatment_id.start_date', '<=', day),
            '|', ('treatment_id.end_date', '=', False), ('treatment_id.end_date', '>=', day),
            ('treatment_id.resident_id.state', '=', 'activo'),
        ] + self.env['cs.medical.treatment.line']._current_domain(day))
        existing = {
            (toma.line_id.id, toma.scheduled_datetime)
            for toma in self.search([('line_id', 'in', lines.ids), ('scheduled_date', '=', day)])
        }
        vals_list = []
        for line in lines:
            for slot in line.time_ids:
                when = local_to_utc(day, slot.time, tz)
                if (skip_before and when < skip_before) or (line.id, when) in existing:
                    continue
                vals_list.append({
                    'resident_id': line.treatment_id.resident_id.id,
                    'treatment_id': line.treatment_id.id,
                    'line_id': line.id,
                    'medication_name': line.description,
                    'dose': line.dose,
                    'route': line.route,
                    'scheduled_datetime': when,
                })
        return self.create(vals_list)

    @api.model
    def _cron_generate_today(self):
        self._generate_for_date(fields.Date.context_today(self.with_context(tz=DEFAULT_TZ)))

    def action_generate_today(self):
        """Button: today's doses for treatments started after the daily run; times already past are skipped.

        Not ``@api.model``: a list header button is called with the selected ids (none, here)."""
        today = fields.Date.context_today(self)
        created = self._generate_for_date(today, skip_before=fields.Datetime.now())
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'title': _('Hoja de administración'), 'type': 'success', 'sticky': False,
                'message': _('Tomas nuevas generadas: %s', len(created)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    # ── Marking ───────────────────────────────────────────────────────────────
    def _mark(self, state, given_by=None, when=None, notes=None):
        for toma in self:
            if toma.state != 'pending':
                raise UserError(_('La toma «%s» ya está marcada.', toma.name))
            person = given_by or toma.given_by_id
            if not person:
                raise UserError(_('Indica quién da la medicación antes de marcar la toma.'))
            values = {
                'state': state, 'given_by_id': person.id,
                'actual_datetime': when or fields.Datetime.now(),
            }
            if notes is not None:
                values['notes'] = notes
            toma.write(values)
        return True

    def action_give(self, given_by=None, when=None, notes=None):
        return self._mark('given', given_by, when, notes)

    def action_not_given(self, given_by=None, when=None, notes=None):
        return self._mark('not_given', given_by, when, notes)

    def action_reject(self, given_by=None, when=None, notes=None):
        return self._mark('rejected', given_by, when, notes)

    # ── Overdue alert ─────────────────────────────────────────────────────────
    @api.model
    def _alert_margin(self) -> int:
        raw = self.env['ir.config_parameter'].sudo().get_param(ALERT_MARGIN_PARAM)
        try:
            return int(raw) if raw else DEFAULT_ALERT_MARGIN_MINUTES
        except ValueError:
            return DEFAULT_ALERT_MARGIN_MINUTES

    def _is_overdue(self, now=None, margin_minutes=None) -> bool:
        self.ensure_one()
        if self.state != 'pending' or not self.scheduled_datetime:
            return False
        now = now or fields.Datetime.now()
        margin = self._alert_margin() if margin_minutes is None else margin_minutes
        return self.scheduled_datetime + timedelta(minutes=margin) < now

    def _alert_recipients(self):
        users = self.env['res.users']
        group = self.env.ref(ALERT_GROUP_XMLID, raise_if_not_found=False)
        if group:
            users |= self.env['res.users'].sudo().search([('group_ids', 'in', group.id)])
        if self.treatment_id.responsible_id.user_id:
            users |= self.treatment_id.responsible_id.user_id
        return users

    @api.model
    def _alert_overdue(self, now=None, margin_minutes=None):
        """One to-do per overdue pending dose, once, for nursing/medical users and the prescriber."""
        now = now or fields.Datetime.now()
        margin = self._alert_margin() if margin_minutes is None else margin_minutes
        overdue = self.search([
            ('state', '=', 'pending'), ('alerted', '=', False),
            ('scheduled_datetime', '<', now - timedelta(minutes=margin)),
        ])
        for toma in overdue:
            for user in toma._alert_recipients():
                toma.sudo().activity_schedule(
                    'mail.mail_activity_data_todo', user_id=user.id,
                    summary=_('Toma sin marcar: %s', toma.name),
                )
        overdue.write({'alerted': True})
        return overdue

    @api.model
    def _cron_alert_overdue(self):
        self._alert_overdue()
