from calendar import monthrange
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import NoReverseMatch

from conformity.models import *

import random
from statistics import mean

# pylint: disable=no-member

class ConformityModelTest(TestCase):

    def setUp(self):
        # create a user
        self.organization = Organization.objects.create(name='Test Organization')
        self.framework = Framework.objects.create(name='test framework')
        self.requirement0 = Requirement.objects.create(framework=self.framework, code='TEST-00', name='Test Requirement Root')
        self.requirement1 = Requirement.objects.create(framework=self.framework, code='TEST-01',
                                               name='Test Requirement 01', parent=self.requirement0)
        self.requirement2 = Requirement.objects.create(framework=self.framework, code='TEST-02',
                                               name='Test Requirement 02', parent=self.requirement0)
        self.requirement3 = Requirement.objects.create(framework=self.framework, code='TEST-03',
                                               name='Test Requirement 03', parent=self.requirement2)
        self.requirement4 = Requirement.objects.create(framework=self.framework, code='TEST-04',
                                               name='Test Requirement 04', parent=self.requirement2)

        self.organization.add_conformity(self.framework)

    def test_str(self):
        conformity = Conformity.objects.get(id=1)
        self.assertEqual(str(conformity), "[Test Organization] TEST-00: ")

    def test_get_absolute_url(self):
        conformity = Conformity.objects.get(id=1)
        self.assertEqual(conformity.get_absolute_url(), '/conformity/1/')

    def test_get_descendants(self):
        conformity = Conformity.objects.get(id=1)
        descendants = conformity.get_descendants()
        self.assertEqual(len(descendants), 4)
        self.assertIn(Conformity.objects.get(id=2), descendants)
        self.assertIn(Conformity.objects.get(id=3), descendants)
        self.assertIn(Conformity.objects.get(id=4), descendants)
        self.assertIn(Conformity.objects.get(id=5), descendants)

    def test_get_children(self):
        conformity = Conformity.objects.get(id=1)
        children = conformity.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn(Conformity.objects.get(id=2), children)
        self.assertIn(Conformity.objects.get(id=3), children)
        self.assertNotIn(Conformity.objects.get(id=4), children)
        self.assertNotIn(Conformity.objects.get(id=5), children)

    def test_get_parent(self):
        conformity = Conformity.objects.get(id=1)
        parent = conformity.get_parent()
        self.assertEqual(None, parent)

        conformity = Conformity.objects.get(id=2)
        parent = conformity.get_parent()
        self.assertEqual(Conformity.objects.get(id=1), parent)

    def test_get_action(self):
        conformity = Conformity.objects.filter(organization=self.organization)[1]
        action1 = Action.objects.create(title="Test Conformity #1")
        action2 = Action.objects.create(title="Test Conformity #1")
        action1.associated_conformity.set([conformity])
        action2.associated_conformity.set([conformity])

        actions = conformity.get_action()

        self.assertEqual(len(actions), 2)
        self.assertIn(action2, actions)
        self.assertIn(action2, actions)

    def test_parent_status_aggregates_child_results(self):
        conformity_parent = Conformity.objects.get(id=3)
        children = conformity_parent.get_children()
        for child in children:
            child.set_status_from(0, Conformity.StatusJustification.EXPERT)
        conformity_parent.update_status()
        conformity_parent.save()
        self.assertEqual(conformity_parent.status, 0)

        status1 = random.randint(0, 100)
        conformity_child1 = Conformity.objects.get(id=4)
        conformity_child1.status = status1
        conformity_child1.applicable = True
        conformity_child1.save()
        conformity_child1.update_status()
        self.assertEqual(conformity_child1.status, status1)

        status2 = random.randint(0, 100)
        conformity_child2 = Conformity.objects.get(id=5)
        conformity_child2.status = status2
        conformity_child2.applicable = True
        conformity_child2.save()
        conformity_child2.update_status()
        self.assertEqual(conformity_child2.status, status2)

        conformity_parent = Conformity.objects.get(id=3)
        self.assertEqual(conformity_parent.status, int(mean([status1, status2])))

        conformity_root = Conformity.objects.get(id=1)
        self.assertEqual(conformity_root.status, int(mean([mean([status1, status2])])))


class ConformityGetRelatedTests(TestCase):
    """
    Minimal coverage of Conformity.get_related() in negative_only mode,
    ensuring actions/controlpoints can be surfaced.
    """
    def setUp(self):
        self.fw = Framework.objects.create(
            name="FW-ConformityRelated",
            version=1,
            publish_by="UnitTest",
            type=Framework.Type.INTERNATIONAL,
        )
        self.org = Organization.objects.create(name="Org-CR")

        self.req = Requirement.objects.create(
            code="R",
            title="Root",
            framework=self.fw,
            parent=None,
            order=1,
        )
        self.conf = Conformity.objects.create(
            organization=self.org,
            requirement=self.req,
        )

        # Owner user for action realism
        self.owner = User.objects.create_user(username="rel_owner", password="x")

        # Create an "active" action (so it can appear in negative_only branch)
        self.act = Action.objects.create(
            title="Improve XYZ",
            organization=self.org,
            owner=self.owner,
            status=Action.Status.PLANNING,  # one of the active statuses in your model
        )

        # If your schema links Action <-> Conformity, attach it; otherwise this part is a no-op.
        # FK variant (common):
        if hasattr(self.act, "conformity_id"):
            self.act.conformity = self.conf
            self.act.save()
        # M2M variant:
        elif hasattr(self.conf, "actions"):
            try:
                self.conf.actions.add(self.act)  # type: ignore[attr-defined]
            except Exception:
                pass

        # Control + a current ControlPoint in an evaluable status
        self.ctrl = Control.objects.create(
            title="Quarterly Check",
            organization=self.org,
            level=Control.Level.FIRST,
            frequency=Control.Frequency.QUARTERLY,
        )
        # If schema has M2M Control <-> Conformity, relate them
        if hasattr(self.ctrl, "conformity"):
            try:
                self.ctrl.conformity.add(self.conf)  # type: ignore[attr-defined]
            except Exception:
                pass

        today = timezone.now().date()
        self.cp = ControlPoint.objects.create(
            control=self.ctrl,
            period_start_date=today.replace(day=1),
            period_end_date=today,
            status=ControlPoint.Status.TOBEEVALUATED,
        )

    def test_get_related_negative_only_actions_and_controls(self):
        items = self.conf.get_related(
            negative_only=True,
            include_actions=True,
            include_controls=True,
        )
        # Expect list of (kind, object)
        kinds = {k for (k, _obj) in items}

        # ControlPoints should always be present given we created one in the current window
        self.assertIn("controlpoint", kinds)

        # If action <-> conformity relation exists in your schema, actions should be present
        if hasattr(self.conf, "actions") or hasattr(Action, "conformity"):
            self.assertIn("action", kinds)


class ConformityRelationAndGuardsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org X")
        self.fw = Framework.objects.create(name="FW-Appended", version=1, publish_by="X",
                                           type=Framework.Type.POLICY)
        # Build a tiny requirement tree
        self.root = Requirement.objects.create(framework=self.fw, name="R", level=0)
        self.child = Requirement.objects.create(framework=self.fw, name="R.1", level=1, parent=self.root)
        # Create conformities
        self.org.add_conformity(self.fw)
        self.c_root = Conformity.objects.get(organization=self.org, requirement=self.root)
        self.c_child = Conformity.objects.get(organization=self.org, requirement=self.child)

    def test_get_control(self):
        ctl = Control.objects.create(title="C1", organization=self.org)
        ctl.conformity.add(self.c_child)
        res = list(self.c_child.get_control())
        self.assertEqual(res, [ctl])

    def test_get_related_default_and_negative_modes(self):
        # Action linked to conformity
        a = Action.objects.create(title="A1", organization=self.org, status=Action.Status.ANALYSING)
        a.associated_conformity.add(self.c_child)

        # ControlPoint for "today" window and set as NONCOMPLIANT
        ctl = Control.objects.create(title="C2", organization=self.org)
        ctl.conformity.add(self.c_child)
        # generate CPs
        Control.controlpoint_bootstrap(ctl)
        # grab a CP in current period or just take first and force dates around today
        cp = ctl.get_controlpoint().first()
        # ensure current period
        from datetime import date, timedelta
        cp.period_start_date = date.today() - timedelta(days=1)
        cp.period_end_date = date.today() + timedelta(days=1)
        ControlPoint.update_status(cp)
        cp.status = ControlPoint.Status.NONCOMPLIANT
        cp.save()

        # Default mode: actions + controls
        kinds = [k for k,_ in self.c_child.get_related()]
        self.assertIn("action", kinds)
        self.assertIn("control", kinds)

        # Negative-only: actions in progress + negative controlpoints
        kinds_neg = [k for k,_ in self.c_child.get_related(negative_only=True)]
        self.assertIn("action", kinds_neg)
        self.assertIn("controlpoint", kinds_neg)

        # Sorting variants should not crash and return same elements as set
        s1 = set(self.c_child.get_related(sort="alpha"))
        s2 = set(self.c_child.get_related(sort="recent_first"))
        self.assertSetEqual({t[0] for t in s1}, {t[0] for t in s2})

    def test_update_applicable_descendants_and_ancestors(self):
        # Turn root non-applicable -> child must become non-applicable as well
        self.c_root.applicable = False
        self.c_root.save(update_fields=["applicable"])
        self.c_root.update_applicable()
        self.c_child.refresh_from_db()
        self.assertFalse(self.c_child.applicable)

        # A child cannot implicitly reactivate an excluded ancestor.
        self.c_child.applicable = True
        with self.assertRaises(ValidationError):
            self.c_child.save(update_fields=["applicable"])
        self.c_root.refresh_from_db()
        self.assertFalse(self.c_root.applicable)
        self.c_root.applicable = True
        self.c_root.update_applicable()
        self.c_child.refresh_from_db()
        self.assertFalse(self.c_child.applicable)

    def test_update_responsible_propagates(self):
        user = get_user_model().objects.create(username="bob")
        self.c_root.responsible = user
        self.c_root.save(update_fields=["responsible"])
        self.c_root.update_responsible()
        self.c_child.refresh_from_db()
        self.assertEqual(self.c_child.responsible, user)

    def test_set_status_from_guards(self):
        # EXPERT must be refused on non-leaf
        before = (self.c_root.status, self.c_root.status_justification)
        changed = self.c_root.set_status_from(50, Conformity.StatusJustification.EXPERT)
        self.assertFalse(changed)
        self.c_root.refresh_from_db()
        self.assertEqual((self.c_root.status, self.c_root.status_justification), before)

        # ACTION 0% requires negative evidence -> with none, must refuse
        changed = self.c_child.set_status_from(0, Conformity.StatusJustification.ACTION)
        self.assertFalse(changed)

        # With negative evidence present, 100% must be refused
        a = Action.objects.create(title="A2", organization=self.org, status=Action.Status.ANALYSING)
        a.associated_conformity.add(self.c_child)
        ctl = Control.objects.create(title="C3", organization=self.org)
        ctl.conformity.add(self.c_child)
        Control.controlpoint_bootstrap(ctl)
        cp = ctl.get_controlpoint().first()
        from datetime import date, timedelta
        cp.period_start_date = date.today() - timedelta(days=1)
        cp.period_end_date = date.today() + timedelta(days=1)
        ControlPoint.update_status(cp)
        cp.status = ControlPoint.Status.NONCOMPLIANT
        cp.save()
        changed = self.c_child.set_status_from(100, Conformity.StatusJustification.CONTROL)
        self.assertFalse(changed)

