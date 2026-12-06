"""Tries again what repeating cannot harm, with growing pauses; each try's answer is logged, never a body or a token."""

import sys

TRIES = 4
FIRST_PAUSE = 5


def retried(machine, what, call, tries=TRIES):
    """Call until it is done or the tries are used up; the pauses go through the machine, so tests do not wait.

    call() returns (result, answer, again): the answer is a short word of the service's own, such as "HTTP 503", and
    again says whether trying once more may mend it. The last result is returned, whatever it was."""
    pause = FIRST_PAUSE
    for number in range(1, tries + 1):
        result, answer, again = call()
        if not again:
            return result
        last = number == tries
        print(
            f"porelo-host-measure: {what}: try {number} of {tries} got {answer}"
            + ("; giving up" if last else f"; again in {pause} s"),
            file=sys.stderr,
        )
        if last:
            return result
        machine.pause(pause)
        pause *= 2
    return result
