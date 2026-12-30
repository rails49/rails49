"""Dispatcher: admits requests, chooses routes, grants moves deadlock-free.

Everything but `Dispatcher` is internal, and the tests that reach for it
import it by module on purpose.
"""

from tc49.dispatcher.dispatch import Dispatcher as Dispatcher
