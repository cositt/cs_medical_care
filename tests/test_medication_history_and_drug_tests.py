from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestMedicationHistory(TransactionCase):
    """Nacho 16-dic: see the patient's previous medication, with dates, not only the current one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Historial', 'dni': '55555520F', 'fecha_nacimiento': '1980-01-01',
        })
        Treatment = cls.env['cs.medical.treatment']
        cls.old_treatment = Treatment.create({
            'resident_id': cls.resident.id, 'title': 'Pauta antigua', 'treatment_type': 'farmacologico',
            'state': 'completed', 'start_date': date(2026, 1, 10),
        })
        cls.new_treatment = Treatment.create({
            'resident_id': cls.resident.id, 'title': 'Pauta actual', 'treatment_type': 'farmacologico',
            'state': 'active', 'start_date': date(2026, 12, 1),
        })
        Line = cls.env['cs.medical.treatment.line']
        cls.old_line = Line.create({
            'treatment_id': cls.old_treatment.id, 'description': 'Haloperidol 5 mg',
            'end_date': date(2026, 6, 30),
        })
        cls.ended_line = Line.create({
            'treatment_id': cls.new_treatment.id, 'description': 'Lorazepam 1 mg',
            'end_date': date(2026, 12, 5),
        })
        cls.active_line = Line.create({
            'treatment_id': cls.new_treatment.id, 'description': 'Sertralina 50 mg',
        })

    def test_history_lists_active_and_withdrawn_lines_of_every_treatment(self):
        self.assertEqual(
            self.resident.medication_history_line_ids,
            self.old_line | self.ended_line | self.active_line)

    def test_history_shows_start_end_and_status(self):
        by_line = {l.description: l for l in self.resident.medication_history_line_ids}
        self.assertEqual(by_line['Haloperidol 5 mg'].start_date, date(2026, 1, 10))
        self.assertEqual(by_line['Haloperidol 5 mg'].end_date, date(2026, 6, 30))
        self.assertEqual(by_line['Sertralina 50 mg'].start_date, date(2026, 12, 1))
        self.assertFalse(by_line['Sertralina 50 mg'].end_date)

    def test_history_status_follows_the_end_date(self):
        today = date(2026, 12, 16)
        self.assertEqual(self.active_line._history_status(today), 'active')
        self.assertEqual(self.ended_line._history_status(today), 'withdrawn')
        self.assertEqual(self.old_line._history_status(today), 'withdrawn')
        future = self.active_line.copy({'end_date': date(2027, 1, 1)})
        self.assertEqual(future._history_status(today), 'active')

    def test_history_is_ordered_newest_first(self):
        starts = self.resident.medication_history_line_ids.mapped('start_date')
        self.assertEqual(starts, sorted(starts, reverse=True))

    def test_history_is_per_resident(self):
        other = self.env['cs.resident'].create({
            'name': 'Otro Residente', 'dni': '55555521F', 'fecha_nacimiento': '1981-01-01',
        })
        self.assertFalse(other.medication_history_line_ids)


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestDrugAndAlcoholTests(TransactionCase):
    """Nacho 16-dic: drug and alcohol tests during the stay, in «Pruebas clínicas»."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Tests', 'dni': '55555522F', 'fecha_nacimiento': '1980-01-01',
        })
        cls.worker = cls.env['cs.worker'].create({
            'partner_id': cls.env['res.partner'].create({'name': 'Enfermera Test'}).id,
            'job_title': 'enfermero',
        })
        cls.cocaine = cls.env.ref('cs_medical_care.substance_cocaine')
        cls.thc = cls.env.ref('cs_medical_care.substance_cannabis')
        cls.Test = cls.env['cs.medical.clinic.test']

    def _drug_test(self, **vals):
        values = {
            'resident_id': self.resident.id, 'test_category': 'drug', 'title': 'Test multidrogas',
            'test_date': date(2026, 12, 10), 'test_result': 'positive',
            'substance_ids': [(6, 0, (self.cocaine | self.thc).ids)],
            'performed_by_id': self.worker.id,
        }
        values.update(vals)
        return self.Test.create(values)

    def test_drug_test_stores_date_type_substances_result_and_who(self):
        test = self._drug_test()
        self.assertEqual(test.test_category, 'drug')
        self.assertEqual(test.test_date, date(2026, 12, 10))
        self.assertEqual(test.substance_ids, self.cocaine | self.thc)
        self.assertEqual(test.test_result, 'positive')
        self.assertEqual(test.performed_by_id, self.worker)

    def test_alcohol_test_keeps_an_optional_value(self):
        test = self.Test.create({
            'resident_id': self.resident.id, 'test_category': 'alcohol', 'title': 'Alcoholemia',
            'test_result': 'negative', 'result_value': '0,00 mg/L',
            'performed_by_id': self.worker.id,
        })
        self.assertEqual(test.result_value, '0,00 mg/L')
        self.assertIn('Alcohol', test.name)

    def test_result_is_required_for_drug_and_alcohol_tests(self):
        with self.assertRaises(ValidationError):
            self._drug_test(test_result=False)

    def test_result_is_not_required_for_other_tests(self):
        test = self.Test.create({
            'resident_id': self.resident.id, 'test_category': 'lab', 'title': 'Hemograma',
        })
        self.assertTrue(test)

    def test_several_tests_can_be_recorded_during_the_stay(self):
        self._drug_test(test_date=date(2026, 12, 1))
        self._drug_test(test_date=date(2026, 12, 8), test_result='negative', substance_ids=False)
        tests = self.resident.medical_clinic_test_ids.filtered(lambda t: t.test_category == 'drug')
        self.assertEqual(len(tests), 2)

    def test_external_lab_report_can_be_recorded_with_a_pdf(self):
        attachment = self.env['ir.attachment'].create({
            'name': 'analitica.pdf', 'raw': b'%PDF-1.4 test', 'mimetype': 'application/pdf',
        })
        test = self.Test.create({
            'resident_id': self.resident.id, 'test_category': 'lab', 'title': 'Analítica externa',
            'test_date': date(2026, 12, 2), 'result_summary': 'Todo normal',
            'attachment_ids': [(6, 0, attachment.ids)],
        })
        self.assertEqual(test.attachment_ids, attachment)
        self.assertEqual(test.test_category, 'lab')
