import unittest

from parcel.shipping import Delivery, Order, shipping_cost


class TestShipping(unittest.TestCase):
    def test_small_order(self):
        self.assertEqual(shipping_cost(Order(1200)), 495)

    def test_exact_threshold(self):
        self.assertEqual(shipping_cost(Order(5000)), 0)

    def test_free_shipping(self):
        self.assertEqual(shipping_cost(Order(7500)), 0)

    def test_express_is_always_paid(self):
        self.assertEqual(shipping_cost(Order(8000, Delivery.EXPRESS)), 995)

    def test_negative_amount(self):
        with self.assertRaises(ValueError):
            shipping_cost(Order(-10))
