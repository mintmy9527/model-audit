import json
import unittest
from prompts import diff,compare

class Tests(unittest.TestCase):
    def test_cross(self):
        a=dict(system=[dict(type='text',text='测试')])
        b=dict(messages=[dict(role='system',content='前测试后'),dict(role='user',content='secret'),
                         dict(role='developer',content='JSON')])
        self.assertEqual([c['text'] for c in diff(a,b)['changes']],['前','后','JSON'])
    def test_middle(self):
        self.assertEqual(diff(dict(system='ab'),dict(instructions='aXYZb'))['changes'][0]['text'],'XYZ')
    def test_delete(self):
        self.assertEqual(diff(dict(system='abc'),dict(input='x'))['changes'][0]['kind'],'delete')
    def test_equal(self):
        self.assertFalse(diff(dict(system='abc'),dict(instructions='abc'))['changes'])
    def test_compare(self):
        def rows(n):
            return '\n'.join(json.dumps(dict(text=str(i),input_tokens=i+n)) for i in range(3))
        self.assertEqual(compare(rows(0),rows(8))['fixed_delta'],8)
        self.assertIsNone(compare(rows(0),rows(8)+'\n'+rows(9))['fixed_delta'])
        with self.assertRaises(ValueError):
            compare(rows(0),'')
