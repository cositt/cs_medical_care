from datetime import date, datetime

from odoo.service.model import call_kw
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

DAY = date(2026, 12, 14)  # December: Madrid is UTC+1


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestMedicationAdministration(TransactionCase):
    """Ronda Salud (Nacho, 9-12-2026): daily medication administration sheet generated from the
    active pharmacological treatments."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Medicación', 'dni': '55555501A', 'fecha_nacimiento': '1980-01-01',
        })
        cls.nurse = cls._worker('Enfermera Test', 'enfermero')
        cls.Admin = cls.env['cs.medical.administration']

    @classmethod
    def _worker(cls, name, job):
        return cls.env['cs.worker'].create({
            'partner_id': cls.env['res.partner'].create({'name': name}).id, 'job_title': job,
        })

    def _treatment(self, times=(8.0, 20.0), state='active', kind='farmacologico', **vals):
        values = {
            'resident_id': self.resident.id, 'title': 'Tratamiento test', 'treatment_type': kind,
            'state': state, 'start_date': date(2026, 12, 1),
        }
        values.update(vals)
        treatment = self.env['cs.medical.treatment'].create(values)
        self.line = self.env['cs.medical.treatment.line'].create({
            'treatment_id': treatment.id, 'description': 'Sertralina 50 mg', 'dose': '1 comprimido',
            'route': 'oral',
            'time_ids': [(0, 0, {'time': t}) for t in times],
        })
        return treatment

    def _sheet(self, day=DAY):
        return self.Admin.search([('resident_id', '=', self.resident.id), ('scheduled_date', '=', day)],
                                 order='scheduled_datetime')

    # ── Generation ────────────────────────────────────────────────────────────
    def test_one_dose_per_time_of_an_active_treatment(self):
        self._treatment(times=(8.0, 20.5))
        self.Admin._generate_for_date(DAY)
        sheet = self._sheet()
        self.assertEqual(len(sheet), 2)
        self.assertEqual(sheet[0].scheduled_datetime, datetime(2026, 12, 14, 7, 0))   # 08:00 Madrid
        self.assertEqual(sheet[1].scheduled_datetime, datetime(2026, 12, 14, 19, 30))  # 20:30 Madrid
        self.assertEqual(sheet.mapped('state'), ['pending', 'pending'])

    def test_dose_copies_medication_dose_and_route(self):
        self._treatment(times=(8.0,))
        self.Admin._generate_for_date(DAY)
        toma = self._sheet()
        self.assertEqual(toma.medication_name, 'Sertralina 50 mg')
        self.assertEqual(toma.dose, '1 comprimido')
        self.assertEqual(toma.route, 'oral')
        self.assertEqual(toma.treatment_id, self.line.treatment_id)
        self.assertEqual(toma.line_id, self.line)

    def test_generation_is_idempotent(self):
        self._treatment()
        self.Admin._generate_for_date(DAY)
        self.Admin._generate_for_date(DAY)
        self.assertEqual(len(self._sheet()), 2)

    def test_only_active_treatments_generate_doses(self):
        for state in ('planned', 'suspended', 'completed'):
            self._treatment(state=state)
        self.Admin._generate_for_date(DAY)
        self.assertFalse(self._sheet())

    def test_only_pharmacological_treatments_generate_doses(self):
        self._treatment(kind='heridas')
        self.Admin._generate_for_date(DAY)
        self.assertFalse(self._sheet())

    def test_respects_start_and_end_dates(self):
        self._treatment(start_date=date(2026, 12, 15))
        self._treatment(start_date=date(2026, 12, 1), end_date=date(2026, 12, 13))
        self.Admin._generate_for_date(DAY)
        self.assertFalse(self._sheet())

    def test_line_without_times_generates_nothing(self):
        self._treatment(times=())
        self.Admin._generate_for_date(DAY)
        self.assertFalse(self._sheet())

    def test_skip_past_times_when_generating_today_late(self):
        self._treatment(times=(8.0, 20.0))
        now = datetime(2026, 12, 14, 12, 0)  # 13:00 Madrid: 08:00 already passed
        self.Admin._generate_for_date(DAY, skip_before=now)
        sheet = self._sheet()
        self.assertEqual(len(sheet), 1)
        self.assertEqual(sheet.scheduled_datetime, datetime(2026, 12, 14, 19, 0))

    def test_time_must_be_a_valid_hour(self):
        self._treatment(times=())
        with self.assertRaises(ValidationError):
            self.env['cs.medical.treatment.line.time'].create({'line_id': self.line.id, 'time': 24.0})

    def test_same_time_twice_in_a_line_is_refused(self):
        self._treatment(times=(8.0,))
        with self.assertRaises(Exception):
            self.env['cs.medical.treatment.line.time'].create({'line_id': self.line.id, 'time': 8.0})

    # ── Slots (configurable by the client) ────────────────────────────────────
    def _slots_of(self, times):
        self._treatment(times=times)
        self.Admin._generate_for_date(DAY)
        return {int(round(t.scheduled_datetime.hour + 1)) % 24: t.slot_id.name for t in self._sheet()}

    def test_default_slots_follow_the_four_daily_intakes(self):
        slots = self._slots_of((9.0, 14.0, 21.0, 23.0))
        self.assertEqual(slots, {9: 'Desayuno', 14: 'Comida', 21: 'Cena', 23: 'Al acostarse'})

    def test_small_hours_belong_to_the_last_slot_of_the_day(self):
        self.assertEqual(self._slots_of((3.0,)), {3: 'Al acostarse'})

    def test_client_can_change_the_slots(self):
        self.env['cs.medical.administration.slot'].search([('name', '=', 'Cena')]).hour_from = 20.0
        self.assertEqual(self._slots_of((19.0, 21.0)), {19: 'Comida', 21: 'Cena'})

    def test_changing_a_slot_regroups_the_pending_doses_of_today_onwards(self):
        self._treatment(times=(19.0,))
        self.Admin._generate_for_date(DAY)
        toma = self._sheet()
        self.assertEqual(toma.slot_id.name, 'Cena')
        self.env['cs.medical.administration.slot'].search([('name', '=', 'Cena')]).hour_from = 20.0
        self.assertEqual(toma.slot_id.name, 'Comida')

    def test_slot_hour_is_unique_and_valid(self):
        Slot = self.env['cs.medical.administration.slot']
        with self.assertRaises(ValidationError):
            Slot.create({'name': 'Mal', 'hour_from': 25.0})

    # ── Marking ───────────────────────────────────────────────────────────────
    def _toma(self):
        self._treatment(times=(8.0,))
        self.Admin._generate_for_date(DAY)
        return self._sheet()

    def test_give_records_state_time_and_person(self):
        toma = self._toma()
        when = datetime(2026, 12, 14, 7, 10)
        toma.action_give(given_by=self.nurse, when=when, notes='Con el desayuno')
        self.assertEqual(toma.state, 'given')
        self.assertEqual(toma.given_by_id, self.nurse)
        self.assertEqual(toma.actual_datetime, when)
        self.assertEqual(toma.notes, 'Con el desayuno')

    def test_reject_and_not_given(self):
        toma = self._toma()
        toma.action_reject(given_by=self.nurse, notes='Se niega')
        self.assertEqual(toma.state, 'rejected')
        other = self.Admin.create({
            'resident_id': self.resident.id, 'medication_name': 'X',
            'scheduled_datetime': datetime(2026, 12, 14, 19, 0),
        })
        other.action_not_given(given_by=self.nurse, notes='Dormido')
        self.assertEqual(other.state, 'not_given')

    def test_marking_needs_the_person(self):
        toma = self._toma()
        with self.assertRaises(UserError):
            toma.action_give(given_by=self.env['cs.worker'])
        self.assertEqual(toma.state, 'pending')

    def test_a_marked_dose_cannot_be_marked_again(self):
        toma = self._toma()
        toma.action_give(given_by=self.nurse)
        with self.assertRaises(UserError):
            toma.action_reject(given_by=self.nurse)

    def test_actual_time_defaults_to_now(self):
        toma = self._toma()
        toma.action_give(given_by=self.nurse)
        self.assertTrue(toma.actual_datetime)

    # ── Overdue alert ─────────────────────────────────────────────────────────
    def test_overdue_pending_dose_is_flagged(self):
        toma = self._toma()
        now = datetime(2026, 12, 14, 8, 5)  # 08:00 UTC = 09:00 Madrid; scheduled 07:00 UTC
        self.assertTrue(toma._is_overdue(now, margin_minutes=60))
        self.assertFalse(toma._is_overdue(datetime(2026, 12, 14, 7, 30), margin_minutes=60))

    def test_marked_dose_is_never_overdue(self):
        toma = self._toma()
        toma.action_give(given_by=self.nurse)
        self.assertFalse(toma._is_overdue(datetime(2026, 12, 15, 0, 0), margin_minutes=60))

    def test_alert_is_sent_once_per_overdue_dose(self):
        toma = self._toma()
        self.Admin._alert_overdue(now=datetime(2026, 12, 14, 9, 0), margin_minutes=60)
        self.assertTrue(toma.alerted)
        count = self.env['mail.activity'].search_count([
            ('res_model', '=', 'cs.medical.administration'), ('res_id', '=', toma.id)])
        self.Admin._alert_overdue(now=datetime(2026, 12, 14, 10, 0), margin_minutes=60)
        self.assertEqual(self.env['mail.activity'].search_count([
            ('res_model', '=', 'cs.medical.administration'), ('res_id', '=', toma.id)]), count)

    def test_given_by_list_offers_only_active_care_staff(self):
        cook = self._worker('Cocinera Test', 'cocinero')
        idle = self._worker('Enfermera Inactiva', 'enfermero')
        idle.state = 'inactivo'
        domain = self.Admin._fields['given_by_id'].domain
        offered = self.env['cs.worker'].search(
            __import__('ast').literal_eval(domain) if isinstance(domain, str) else domain)
        self.assertIn(self.nurse, offered)
        self.assertNotIn(cook, offered)
        self.assertNotIn(idle, offered)

    # ── List header button and layout (ticket 10-dic) ──────────────────────────
    def test_generate_button_works_as_a_list_header_button(self):
        """The web client calls a header button with the selected ids (none here): it must not fail."""
        self._treatment(times=(23.99,))
        result = call_kw(self.Admin, 'action_generate_today', [[]], {})
        self.assertEqual(result['tag'], 'display_notification')

    def test_generate_button_still_skips_times_already_past(self):
        self._treatment(times=(0.0,))
        call_kw(self.Admin, 'action_generate_today', [[]], {})
        today = self.env['cs.medical.administration'].search([('resident_id', '=', self.resident.id)])
        self.assertFalse(today)

    def test_sheet_opens_with_the_slots_unfolded(self):
        arch = self.env['ir.ui.view'].browse(
            self.env.ref('cs_medical_care.view_administration_list').id)._get_combined_arch()
        self.assertEqual(arch.get('expand'), '1')
