from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestTreatmentLineEndDate(TransactionCase):
    """Ronda Salud (Nacho, 16-12-2026): end date on each treatment line, filled by nursing
    when a medicine is withdrawn. A line past its end date leaves the administration sheet and
    the active treatment, but stays in the patient's history."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Fin Tratamiento', 'dni': '55555510F',
            'fecha_nacimiento': '1980-01-01',
        })
        cls.treatment = cls.env['cs.medical.treatment'].create({
            'resident_id': cls.resident.id, 'title': 'Pauta', 'treatment_type': 'farmacologico',
            'state': 'active', 'start_date': date(2026, 12, 1),
        })
        cls.Line = cls.env['cs.medical.treatment.line']

    def _line(self, name, **vals):
        values = {
            'treatment_id': self.treatment.id, 'description': name, 'dose': '1 comp',
            'route': 'oral', 'time_ids': [(0, 0, {'time': 8.0})],
        }
        values.update(vals)
        return self.Line.create(values)

    def test_line_has_end_date_field(self):
        line = self._line('Sertralina')
        self.assertFalse(line.end_date)
        line.end_date = date(2026, 12, 20)
        self.assertEqual(line.end_date, date(2026, 12, 20))

    def test_end_date_cannot_precede_treatment_start(self):
        with self.assertRaises(ValidationError):
            self._line('Sertralina', end_date=date(2026, 11, 30))

    def test_line_is_current_until_its_end_date(self):
        open_line = self._line('Sin fin')
        ending = self._line('Termina', end_date=date(2026, 12, 15))
        day = date(2026, 12, 15)
        self.assertIn(open_line, self.Line.search(self.Line._current_domain(day)))
        self.assertIn(ending, self.Line.search(self.Line._current_domain(day)))
        day = date(2026, 12, 16)
        self.assertIn(open_line, self.Line.search(self.Line._current_domain(day)))
        self.assertNotIn(ending, self.Line.search(self.Line._current_domain(day)))

    def test_ended_line_generates_no_doses(self):
        ended = self._line('Retirada', end_date=date(2026, 12, 14))
        kept = self._line('Se mantiene')
        self.env['cs.medical.administration']._generate_for_date(date(2026, 12, 15))
        Admin = self.env['cs.medical.administration']
        self.assertFalse(Admin.search([('line_id', '=', ended.id)]))
        self.assertTrue(Admin.search([('line_id', '=', kept.id)]))

    def test_line_still_gives_doses_on_its_last_day(self):
        line = self._line('Último día', end_date=date(2026, 12, 15))
        self.env['cs.medical.administration']._generate_for_date(date(2026, 12, 15))
        self.assertTrue(self.env['cs.medical.administration'].search([('line_id', '=', line.id)]))

    def test_ended_line_stays_in_the_treatment(self):
        ended = self._line('Retirada', end_date=date(2026, 12, 14))
        self.assertIn(ended, self.treatment.line_ids)


@tagged('post_install', '-at_install', 'cs_medical_care')
class TestClinicalJudgmentAndInterview(TransactionCase):
    """Judgment stored on the resident; nursing admission interview, one per resident."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls.env['cs.resident'].create({
            'name': 'Residente Entrevista', 'dni': '55555511G', 'fecha_nacimiento': '1981-02-02',
        })
        cls.Interview = cls.env['cs.nursing.interview']

    def test_resident_keeps_the_clinical_judgment(self):
        self.resident.clinical_judgment = 'Consumo abusivo de sustancias.'
        self.resident.invalidate_recordset()
        self.assertEqual(self.resident.clinical_judgment, 'Consumo abusivo de sustancias.')

    def test_interview_fields(self):
        interview = self.Interview.create({
            'resident_id': self.resident.id,
            'voluntary': 'si',
            'personal_history': 'Hipertensión',
            'addictions': 'Alcohol, cocaína',
            'consumption_start': date(2015, 3, 1),
            'usual_amount': '4 copas al día',
            'last_consumption': date(2026, 12, 10),
            'usual_treatment': 'Enalapril 10 mg',
        })
        self.assertEqual(interview.resident_id, self.resident)
        self.assertEqual(interview.voluntary, 'si')

    def test_one_interview_per_resident(self):
        self.Interview.create({'resident_id': self.resident.id})
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.Interview.create({'resident_id': self.resident.id})

    def test_open_interview_creates_it_once(self):
        action = self.resident.action_open_nursing_interview()
        interview = self.Interview.search([('resident_id', '=', self.resident.id)])
        self.assertEqual(len(interview), 1)
        self.assertEqual(action['res_model'], 'cs.nursing.interview')
        self.assertEqual(action['res_id'], interview.id)
        self.resident.action_open_nursing_interview()
        self.assertEqual(
            self.Interview.search_count([('resident_id', '=', self.resident.id)]), 1)

    def test_resident_points_at_its_interview(self):
        self.assertFalse(self.resident.nursing_interview_id)
        self.resident.action_open_nursing_interview()
        self.resident.invalidate_recordset()
        self.assertTrue(self.resident.nursing_interview_id)
