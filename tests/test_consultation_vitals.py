from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestConsultationVitals(TransactionCase):
    """Ronda Salud (Nacho, 9-12-2026): vital signs and glycaemia recorded in the consultation."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Constantes', 'dni': '55555505E', 'fecha_nacimiento': '1980-01-01',
        })
        cls.doctor = cls.env['cs.worker'].create({
            'partner_id': cls.env['res.partner'].create({'name': 'Médico Constantes'}).id,
            'job_title': 'médico',
        })

    def _consultation(self, **vals):
        values = {'resident_id': self.resident.id, 'medical_professional_id': self.doctor.id}
        values.update(vals)
        return self.env['cs.medical.consultation'].create(values)

    def test_vitals_are_stored(self):
        c = self._consultation(
            blood_pressure_systolic=120, blood_pressure_diastolic=80, heart_rate=72,
            temperature=36.6, oxygen_saturation=97.0, weight=68.5, glycemia=95.0,
            glycemia_moment='fasting',
        )
        self.assertEqual((c.blood_pressure_systolic, c.blood_pressure_diastolic), (120, 80))
        self.assertEqual(c.glycemia, 95.0)
        self.assertEqual(c.glycemia_moment, 'fasting')

    def test_blood_pressure_summary(self):
        self.assertEqual(
            self._consultation(blood_pressure_systolic=130, blood_pressure_diastolic=85).blood_pressure_text,
            '130/85')
        self.assertFalse(self._consultation().blood_pressure_text)

    def test_negative_values_rejected(self):
        for field in ('heart_rate', 'glycemia', 'weight', 'blood_pressure_systolic'):
            with self.assertRaises(ValidationError, msg=field):
                self._consultation(**{field: -1})

    def test_saturation_is_a_percentage(self):
        with self.assertRaises(ValidationError):
            self._consultation(oxygen_saturation=120.0)

    def test_diastolic_cannot_exceed_systolic(self):
        with self.assertRaises(ValidationError):
            self._consultation(blood_pressure_systolic=80, blood_pressure_diastolic=120)

    def test_vitals_are_optional(self):
        self.assertTrue(self._consultation())
