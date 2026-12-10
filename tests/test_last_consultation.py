from datetime import datetime

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestLastConsultation(TransactionCase):
    """Ronda Salud (Nacho, 3-12-2026): last psychiatry and last nursing consultation per
    resident, each with its own list; psychiatry is told apart from general medicine."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls._resident('Residente Consultas', '66666601A')
        cls.psychiatrist = cls._worker('Psiquiatra Test', 'psiquiatra')
        cls.nurse = cls._worker('Enfermera Test', 'enfermero')
        cls.doctor = cls._worker('Médico Test', 'médico')

    @classmethod
    def _resident(cls, name, dni):
        return cls.env['cs.resident'].create({
            'name': name, 'dni': dni, 'fecha_nacimiento': '1980-01-01',
        })

    @classmethod
    def _worker(cls, name, job):
        return cls.env['cs.worker'].create({
            'partner_id': cls.env['res.partner'].create({'name': name}).id, 'job_title': job,
        })

    def _consultation(self, worker, when, state='completada', resident=None):
        return self.env['cs.medical.consultation'].create({
            'resident_id': (resident or self.resident).id,
            'medical_professional_id': worker.id,
            'consultation_date': when,
            'state': state,
        })

    def test_psychiatrist_can_register_a_consultation(self):
        consultation = self._consultation(self.psychiatrist, datetime(2026, 11, 1, 9, 0))
        self.assertEqual(consultation.medical_professional_id.job_title, 'psiquiatra')

    def test_no_consultation_means_no_dates(self):
        self.assertFalse(self.resident.last_psychiatry_consultation_date)
        self.assertFalse(self.resident.last_nursing_consultation_date)

    def test_each_specialty_has_its_own_date(self):
        self._consultation(self.psychiatrist, datetime(2026, 10, 5, 9, 0))
        self._consultation(self.psychiatrist, datetime(2026, 11, 9, 9, 0))
        self._consultation(self.nurse, datetime(2026, 11, 20, 9, 0))
        self.assertEqual(self.resident.last_psychiatry_consultation_date, datetime(2026, 11, 9, 9, 0))
        self.assertEqual(self.resident.last_nursing_consultation_date, datetime(2026, 11, 20, 9, 0))

    def test_general_medicine_counts_for_neither(self):
        self._consultation(self.doctor, datetime(2026, 11, 20, 9, 0))
        self.assertFalse(self.resident.last_psychiatry_consultation_date)
        self.assertFalse(self.resident.last_nursing_consultation_date)

    def test_only_completed_consultations_count(self):
        self._consultation(self.psychiatrist, datetime(2026, 11, 25, 9, 0), state='programada')
        self._consultation(self.psychiatrist, datetime(2026, 11, 26, 9, 0), state='cancelada')
        self.assertFalse(self.resident.last_psychiatry_consultation_date)
        consultation = self._consultation(self.psychiatrist, datetime(2026, 11, 2, 9, 0), state='programada')
        consultation.state = 'completada'
        self.assertEqual(self.resident.last_psychiatry_consultation_date, datetime(2026, 11, 2, 9, 0))

    def test_date_follows_a_change_of_professional(self):
        consultation = self._consultation(self.doctor, datetime(2026, 11, 3, 9, 0))
        self.assertFalse(self.resident.last_psychiatry_consultation_date)
        consultation.medical_professional_id = self.psychiatrist
        self.assertEqual(self.resident.last_psychiatry_consultation_date, datetime(2026, 11, 3, 9, 0))

    def test_lists_put_never_seen_first_then_oldest_first(self):
        recent = self._resident('Residente Reciente Psq', '66666602B')
        old = self._resident('Residente Antiguo Psq', '66666603C')
        never = self._resident('Residente Nunca Psq', '66666604D')
        self._consultation(self.psychiatrist, datetime(2026, 11, 28, 9, 0), resident=recent)
        self._consultation(self.psychiatrist, datetime(2026, 8, 1, 9, 0), resident=old)
        ordered = self.env['cs.resident'].search(
            [('id', 'in', (recent | old | never).ids)],
            order='last_psychiatry_consultation_date asc nulls first, id')
        self.assertEqual(ordered.ids, [never.id, old.id, recent.id])

    def test_lists_exist_for_psychiatry_and_nursing(self):
        for action_xmlid, view_xmlid, field in (
            ('action_resident_last_psychiatry', 'view_resident_last_psychiatry_list',
             'last_psychiatry_consultation_date'),
            ('action_resident_last_nursing', 'view_resident_last_nursing_list',
             'last_nursing_consultation_date'),
        ):
            action = self.env.ref('cs_medical_care.' + action_xmlid)
            self.assertEqual(action.res_model, 'cs.resident')
            arch = self.env['cs.resident'].get_view(
                self.env.ref('cs_medical_care.' + view_xmlid).id, view_type='list')['arch']
            self.assertIn('nulls first', arch)
            self.assertIn(field, arch)

    def test_general_medicine_has_its_own_date(self):
        self._consultation(self.doctor, datetime(2026, 11, 3, 9, 0))
        self._consultation(self.doctor, datetime(2026, 11, 28, 9, 0))
        self._consultation(self.nurse, datetime(2026, 12, 1, 9, 0))
        self.assertEqual(self.resident.last_medical_consultation_date, datetime(2026, 11, 28, 9, 0))

    def test_medical_list_exists(self):
        action = self.env.ref('cs_medical_care.action_resident_last_medical')
        self.assertEqual(action.res_model, 'cs.resident')
