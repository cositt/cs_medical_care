from datetime import timedelta

from odoo import _, api, fields, models

from .administration import ALERT_GROUP_XMLID
from .administration_utils import DEFAULT_TZ, utc_to_local

MONITOR_GROUP_XMLID = 'cs_piai.group_cs_monitor'


class MedicalFollowupAppointment(models.Model):
    """External medical appointment (specialist, hospital...) on top of the planned follow-up."""

    _inherit = 'cs.medical.followup'

    is_external_appointment = fields.Boolean(string='Cita externa', tracking=True)
    appointment_datetime = fields.Datetime(string='Fecha y hora de la cita', tracking=True)
    appointment_specialty = fields.Char(string='Especialidad / centro')
    appointment_place = fields.Char(string='Lugar')
    companion_id = fields.Many2one(
        'cs.worker', string='Acompañante', ondelete='set null', tracking=True,
        help='Quien acompaña al residente. Si no tiene usuario propio, el aviso va al usuario compartido '
             'de las monitoras.',
    )
    reminded = fields.Boolean(string='Aviso enviado', copy=False)

    @api.model
    def _appointment_day(self, when):
        return utc_to_local(fields.Datetime.to_datetime(when), DEFAULT_TZ).date()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('appointment_datetime'):
                vals['planned_date'] = self._appointment_day(vals['appointment_datetime'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('appointment_datetime'):
            vals = dict(vals, planned_date=self._appointment_day(vals['appointment_datetime']),
                        reminded=False)
        return super().write(vals)

    # ── Reminder the day before ───────────────────────────────────────────────
    def _reminder_users(self):
        self.ensure_one()
        Users = self.env['res.users'].sudo()
        users = Users.browse()
        medical = self.env.ref(ALERT_GROUP_XMLID, raise_if_not_found=False)
        if medical:
            users |= Users.search([('group_ids', 'in', medical.id)])
        users |= self.coordinator_id.user_id
        if self.companion_id.user_id:
            users |= self.companion_id.user_id
        else:
            monitors = self.env.ref(MONITOR_GROUP_XMLID, raise_if_not_found=False)
            if monitors:
                users |= Users.search([('group_ids', 'in', monitors.id)])
        return users or self.env.user

    @api.model
    def _cron_remind_appointments(self, today=None):
        today = today or fields.Date.context_today(self.with_context(tz=DEFAULT_TZ))
        due = self.search([
            ('is_external_appointment', '=', True), ('state', '=', 'pending'),
            ('reminded', '=', False),
            ('planned_date', '>=', today), ('planned_date', '<=', today + timedelta(days=1)),
        ])
        for cita in due:
            when = utc_to_local(cita.appointment_datetime, DEFAULT_TZ) if cita.appointment_datetime else None
            summary = _('Cita externa de %(res)s: %(title)s%(hour)s',
                        res=cita.resident_id.name, title=cita.title,
                        hour=when.strftime(' (%d/%m %H:%M)') if when else '')
            for user in cita._reminder_users():
                cita.sudo().activity_schedule(
                    'mail.mail_activity_data_todo', user_id=user.id, summary=summary,
                    note=cita.appointment_place or '',
                )
        due.sudo().write({'reminded': True})
        return due
