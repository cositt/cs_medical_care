from datetime import date

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestExternalAppointment(TransactionCase):
    """Ronda Salud (Nacho, 9-12-2026): external medical appointments with date and time, place and
    companion, and a reminder the day before. The resident is never e-mailed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Cita', 'dni': '55555504D', 'fecha_nacimiento': '1980-01-01',
        })
        cls.Followup = cls.env['cs.medical.followup']
        cls.user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Acompañante', 'login': 'acompanante_cita', 'email': 'acomp@example.invalid',
        })
        cls.companion = cls.env['cs.worker'].create({
            'partner_id': cls.user.partner_id.id, 'job_title': 'cuidador', 'user_id': cls.user.id,
        })

    def _appointment(self, when='2026-12-15 08:30:00', **vals):
        values = {
            'resident_id': self.resident.id, 'title': 'Cardiología', 'is_external_appointment': True,
            'appointment_datetime': when, 'appointment_place': 'Hospital Clínico, consulta 4',
            'companion_id': self.companion.id,
        }
        values.update(vals)
        return self.Followup.create(values)

    def test_planned_date_follows_the_madrid_day(self):
        late = self._appointment('2026-12-15 23:30:00')   # 00:30 of the 16th in Madrid
        self.assertEqual(late.planned_date, date(2026, 12, 16))

    def test_reminder_the_day_before_goes_to_the_companion(self):
        cita = self._appointment()
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        users = cita.activity_ids.mapped('user_id')
        self.assertIn(self.user, users)
        self.assertTrue(cita.reminded)

    def test_no_reminder_before_the_day_before(self):
        cita = self._appointment()
        self.Followup._cron_remind_appointments(today=date(2026, 12, 13))
        self.assertFalse(cita.activity_ids)
        self.assertFalse(cita.reminded)

    def test_reminder_is_sent_once(self):
        cita = self._appointment()
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        count = len(cita.activity_ids)
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        self.assertEqual(len(cita.activity_ids), count)

    def test_cancelled_or_done_appointments_are_not_reminded(self):
        cita = self._appointment(state='cancelled')
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        self.assertFalse(cita.activity_ids)

    def test_plain_followups_are_not_reminded(self):
        plain = self.Followup.create({
            'resident_id': self.resident.id, 'title': 'Revisión', 'planned_date': '2026-12-15',
        })
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        self.assertFalse(plain.activity_ids)

    def test_reminder_never_emails_the_resident(self):
        cita = self._appointment()
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        resident_partner = self.resident.partner_id
        if resident_partner:
            mails = self.env['mail.mail'].search([('recipient_ids', 'in', resident_partner.ids)])
            self.assertFalse(mails)
            self.assertNotIn(resident_partner, cita.activity_ids.mapped('user_id.partner_id'))

    def test_without_user_the_shared_monitor_user_is_warned(self):
        monitor_group = self.env.ref('cs_piai.group_cs_monitor', raise_if_not_found=False)
        if not monitor_group:
            self.skipTest('cs_piai not installed')
        shared = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Monitoras', 'login': 'monitoras_cita', 'email': 'mon@example.invalid',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id, monitor_group.id])],
        })
        cita = self._appointment(companion_id=False)
        self.Followup._cron_remind_appointments(today=date(2026, 12, 14))
        self.assertIn(shared, cita.activity_ids.mapped('user_id'))


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestAppointmentReminderCron(TransactionCase):
    """The day-before reminder must actually be scheduled, not only implemented."""

    def test_reminder_cron_exists_and_is_active_daily(self):
        cron = self.env.ref('cs_medical_care.cron_remind_appointments', raise_if_not_found=False)
        self.assertTrue(cron, 'Falta la tarea programada del aviso de citas externas.')
        self.assertTrue(cron.active)
        self.assertEqual((cron.interval_number, cron.interval_type), (1, 'days'))
        self.assertIn('_cron_remind_appointments', cron.code)
