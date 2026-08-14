import tempfile, unittest
from pathlib import Path
from rooom_memory.core import MemoryStore

class MemoryTests(unittest.TestCase):
    def test_scope_search_and_forget(self):
        with tempfile.TemporaryDirectory() as d:
            s=MemoryStore(Path(d)/'m.db')
            m=s.add('a','database','PostgreSQL is preferred',kind='preference',importance=.9)
            self.assertTrue(s.search('a','PostgreSQL'))
            self.assertFalse(s.search('b','PostgreSQL'))
            s.forget('a',m.id)
            self.assertFalse(s.search('a','PostgreSQL'))
if __name__=='__main__': unittest.main()
