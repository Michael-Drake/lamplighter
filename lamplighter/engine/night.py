"""Which night it is. A night runs noon to noon: 00:30 belongs to the evening before."""
import datetime

from lamplighter.engine import settings, trees


def tonight(now=None):
    """The date of the night `now` (default: the time where the trees are) belongs to."""
    return ((now or settings.now(trees.MAPS["dir"])) - datetime.timedelta(hours=12)).date()
