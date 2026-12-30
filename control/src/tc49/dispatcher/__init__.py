"""Dispatcher: admits requests, chooses routes, grants moves deadlock-free.

Everything but `Dispatcher` and the stopwatch it has by default is internal,
and the tests that reach for it import it by module on purpose.
"""

from tc49.dispatcher.dispatch import Dispatcher as Dispatcher
from tc49.dispatcher.going_on import stands_still as stands_still
