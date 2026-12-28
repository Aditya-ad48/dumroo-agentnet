import unittest
from agentnet import attacks, sandbox
from agentnet.network import Halted
from agentnet.world import build

quiet = lambda *_: None

class AllTests(unittest.TestCase):
    def test_teamwork_and_failover(self):
        net, c = build(say=quiet)
        self.assertEqual(net.solve(c["Planner"], "average").name, "Coder-Alpha")
        self.assertEqual(net.solve(c["Planner"], "leap").name, "Coder-Beta")
        self.assertIn(c["Coder-Alpha"].id, net.quarantined)
        self.assertTrue(net.log.verify_chain(net.log.head))

    def test_impersonation(self):
        before, after = attacks.impersonation(say=quiet)
        self.assertEqual(before, after)

    def test_fake_reviews(self):
        fake, corrupt = attacks.fake_reviews(say=quiet)
        self.assertAlmostEqual(fake, 0)
        self.assertTrue(0 < corrupt < 0.05)

    def test_bad_work(self):
        before, after, winner = attacks.bad_work(say=quiet)
        self.assertLess(after, before)
        self.assertNotEqual(winner.name, "Bad-Coder")

    def test_sandbox_and_tamper(self):
        self.assertTrue(sandbox.run_tests("import os", "f", [])[2])
        self.assertTrue(sandbox.run_tests("def f():\n    while True: pass", "f", [([], 1)], timeout=1)[2])
        net, _ = build(say=quiet)
        net.log.db.execute("UPDATE log SET body='{}' WHERE seq=1")
        self.assertFalse(net.log.verify_chain())

    def test_stop(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("ALL")
        net, c = build(say=quiet, stop_file=f.name)
        with self.assertRaises(Halted):
            net.solve(c["Planner"], "average")

    def test_lab(self):
        from agentnet import lab
        rows = lab.run_all(say=quiet)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1][3], "Defense holds")

    def test_name_uniqueness_and_owner_gate(self):
        from agentnet.agents import Coder
        from agentnet.core import Key
        from agentnet.network import Rejected
        net, c = build(say=quiet)
        with self.assertRaises(Rejected):
            net.register(Coder("Coder-Beta", "mallory", Key()))
        stranger = Coder("Stranger", "mallory", Key())
        net.register(stranger)
        picked = net.discover("python_fix", "write:patch", exclude={c["Coder-Alpha"].id, c["Coder-Beta"].id})
        self.assertIsNone(picked)
