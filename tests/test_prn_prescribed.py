from datetime import date, datetime

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestPrescribedPrn(TransactionCase):
    """Ronda Salud (Nacho, 9-12-2026): "si precisa" medication prescribed with a daily maximum,
    a reason and a flag saying whether the monitors may give it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente PRN', 'dni': '55555502B', 'fecha_nacimiento': '1980-01-01',
        })
        cls.worker = cls.env['cs.worker'].create({
            'partner_id': cls.env['res.partner'].create({'name': 'Monitora PRN'}).id,
            'job_title': 'cuidador',
        })
        cls.treatment = cls.env['cs.medical.treatment'].create({
            'resident_id': cls.resident.id, 'title': 'Pauta PRN', 'treatment_type': 'farmacologico',
            'state': 'active', 'start_date': date(2026, 12, 1),
        })
        cls.Line = cls.env['cs.medical.treatment.line']
        cls.Rescue = cls.env['cs.medical.prn.rescue']

    def _prn_line(self, **vals):
        values = {
            'treatment_id': self.treatment.id, 'description': 'Lorazepam 1 mg', 'dose': '1 comprimido',
            'route': 'oral', 'is_prn': True, 'prn_max_doses': 2, 'prn_indication': 'Agitación intensa',
        }
        values.update(vals)
        return self.Line.create(values)

    def _rescue(self, line, when='2026-12-14 10:00:00', **vals):
        values = {
            'resident_id': self.resident.id, 'line_id': line.id, 'rescue_datetime': when,
            'professional_id': self.worker.id,
        }
        values.update(vals)
        return self.Rescue.create(values)

    # ── Prescription ──────────────────────────────────────────────────────────
    def test_monitor_flag_needs_prn(self):
        with self.assertRaises(ValidationError):
            self.Line.create({
                'treatment_id': self.treatment.id, 'description': 'Sertralina',
                'prn_monitor_allowed': True,
            })

    def test_negative_max_rejected(self):
        with self.assertRaises(ValidationError):
            self._prn_line(prn_max_doses=-1)

    def test_prn_line_generates_no_scheduled_doses(self):
        line = self._prn_line(time_ids=[(0, 0, {'time': 8.0})])
        self.env['cs.medical.administration']._generate_for_date(date(2026, 12, 14))
        self.assertFalse(self.env['cs.medical.administration'].search([('line_id', '=', line.id)]))

    # ── Registering a rescue from the prescription ────────────────────────────
    def test_rescue_copies_data_from_the_prescribed_line(self):
        line = self._prn_line()
        rescue = self.Rescue.new({'resident_id': self.resident.id, 'line_id': line.id})
        rescue._onchange_line_id()
        self.assertEqual(rescue.medication_name, 'Lorazepam 1 mg')
        self.assertEqual(rescue.dose, '1 comprimido')
        self.assertEqual(rescue.route, 'oral')
        self.assertEqual(rescue.reason, 'Agitación intensa')

    def test_rescue_line_must_be_prn_of_the_same_resident(self):
        plain = self.Line.create({'treatment_id': self.treatment.id, 'description': 'Sertralina'})
        with self.assertRaises(ValidationError):
            self._rescue(plain, medication_name='x', dose='x', reason='x')
        other = self.env['cs.resident'].create({
            'name': 'Otro Residente', 'dni': '55555503C', 'fecha_nacimiento': '1981-01-01',
        })
        with self.assertRaises(ValidationError):
            self._rescue(self._prn_line(), resident_id=other.id)

    # ── Daily maximum ─────────────────────────────────────────────────────────
    def test_count_today_by_madrid_day(self):
        line = self._prn_line()
        self._rescue(line, '2026-12-14 10:00:00')
        self._rescue(line, '2026-12-14 22:30:00')   # 23:30 Madrid, same day
        late = self._rescue(line, '2026-12-14 23:30:00')  # 00:30 of the 15th in Madrid
        self.assertEqual(late.doses_in_day, 1)

    def test_over_max_flags_and_warns_the_medical_team(self):
        line = self._prn_line(prn_max_doses=2)
        self._rescue(line, '2026-12-14 08:00:00')
        self._rescue(line, '2026-12-14 12:00:00')
        third = self._rescue(line, '2026-12-14 16:00:00')
        self.assertTrue(third.exceeds_max)
        self.assertTrue(third.activity_ids)
        self.assertIn('máximo', ' '.join(third.message_ids.mapped('body')).lower())

    def test_within_max_does_not_warn(self):
        line = self._prn_line(prn_max_doses=2)
        first = self._rescue(line, '2026-12-14 08:00:00')
        self.assertFalse(first.exceeds_max)
        self.assertFalse(first.activity_ids)

    def test_no_max_means_no_limit(self):
        line = self._prn_line(prn_max_doses=0)
        for hour in (8, 9, 10):
            rescue = self._rescue(line, '2026-12-14 %02d:00:00' % hour)
        self.assertFalse(rescue.exceeds_max)
