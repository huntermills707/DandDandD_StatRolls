from collections import Counter, defaultdict
from math import comb


def kept_sum_probs(groups, start, end):
    '''
    Exact distribution of the sum of sorted draws, keeping only some positions.

    Instead of listing every outcome, this walks the possible values from low
    to high. At each value it decides how many draws from each group land on
    it. Draws are placed in sorted order, so a draw's position says whether it
    is kept or dropped.

    Parameters:
        groups (list): (probs, count) pairs; count independent draws from probs
        start (int): first sorted position to keep
        end (int): position after the last one to keep

    Returns:
        out (dict): probability of each sum
    '''
    # state: (draws still to place per group, sum of kept draws) -> probability
    states = {(tuple(count for _, count in groups), 0): 1.0}
    total = sum(count for _, count in groups)

    for val in sorted(set().union(*(probs for probs, _ in groups))):
        for g, (probs, _) in enumerate(groups):
            p = probs.get(val, 0)
            if not p:
                continue
            updated = defaultdict(float)
            for (left, kept_sum), prob in states.items():
                pos = total - sum(left)
                for n in range(left[g] + 1):
                    # n draws of this value fill positions pos to pos + n - 1
                    kept = max(0, min(pos + n, end) - max(pos, start))
                    state = (left[:g] + (left[g] - n,) + left[g+1:],
                             kept_sum + kept * val)
                    updated[state] += prob * comb(left[g], n) * p**n
            states = updated

    out = defaultdict(float)
    for (left, kept_sum), prob in states.items():
        if not any(left):
            out[kept_sum] += prob
    return dict(sorted(out.items()))


def position_probs(probs, n, pos):
    '''
    Distribution of the value at one sorted position among n equal draws

    Parameters:
        probs (dict): probability of each value for a single draw
        n (int): number of draws
        pos (int): sorted position, 0 is the lowest

    Returns:
        out (dict): probability of each value at that position
    '''
    out = {}
    below = previous = 0
    for val in sorted(probs):
        below = min(below + probs[val], 1.0)
        # position pos is at most val when more than pos draws are
        at_most = sum(comb(n, k) * below**k * (1 - below)**(n - k)
                      for k in range(pos + 1, n + 1))
        out[val] = max(at_most - previous, 0.0)
        previous = at_most
    return out


def get_cprobs(probs):
    '''
    Function to calculate cumulative distribution

    Parameters:
        probs (dict): dict of val:probability pairs

    Returns:
        cprobs (dict): dict of val:cumlative_probability pairs
    '''
    cprobs = {}
    total = 0
    for val in sorted(probs):
        total += probs[val]
        cprobs[val] = total
    return cprobs


def calculate_roll(dice, low, high):
    '''
    Function to calculate probability of a specific value for a pool of dice

    Parameters:
        dice (list of list of int/float): input dice pool
        low (int): number of lowest to drop
        high (int): number of higest to drop

    Returns:
        roll_probs (dict): probability of a specific value
        roll_cprobs (dict): cumlative probability of a specific value
    '''
    # identical dice are handled together
    groups = [({val: cnt / len(die) for val, cnt in Counter(die).items()}, count)
              for die, count in Counter(tuple(sorted(die)) for die in dice).items()]
    roll_probs = kept_sum_probs(groups, low, len(dice) - high)
    return roll_probs, get_cprobs(roll_probs)


def calculate_stats(roll_probs, z,
                    drop_lowest_stat, drop_highest_stat,
                    replace_lowest_bool, replace_lowest_value,
                    replace_highest_bool, replace_highest_value):
    '''
    Function to calculate stat probabilities

    Parameters:
        roll_probs (list): dict of probabilities of getting a roll
        z (int): number of stats 
        drop_lowest_stat (int): number of lowest stats to be dropped
        drop_highest_stat (int): number of highest stats to be dropped
        replace_lowest_bool (bool): select if lowest stat is replaced
        replace_lowest_value (int): value to replace lowest stat
        replace_highest_bool (bool): select if highest stat is replaced
        replace_highest_value (int): value to replace higest stat

    Returns:
        stat_probs (dict): dict of probabilities of getting a stat set (cumulative)
        roll_probs_mod (dict): dict of probabilities of getting a roll (modified)
        roll_cprobs_mod (dict): cumlative probability of a specific value (modified)
    '''
    # determine total stats needed after drops
    z_mod = z + drop_lowest_stat + drop_highest_stat

    # sorted positions kept after drops
    start = drop_lowest_stat
    end = z + drop_lowest_stat

    # a replaced stat is a position taken out and a fixed value put in
    fixed = []
    if replace_lowest_bool:
        fixed.append(replace_lowest_value)
        start += 1
    if replace_highest_bool:
        if start < end:
            end -= 1
        else:  # only one stat was left, and it was already replaced
            fixed = []
        fixed.append(replace_highest_value)

    stat_probs = {val + sum(fixed): prob for val, prob in
                  kept_sum_probs([(roll_probs, z_mod)], start, end).items()}

    roll_probs_mod = defaultdict(float)
    for pos in range(start, end):
        for val, prob in position_probs(roll_probs, z_mod, pos).items():
            # normalize by number of stats
            roll_probs_mod[val] += prob / z
    for val in fixed:
        roll_probs_mod[val] += 1 / z
    roll_probs_mod = dict(sorted(roll_probs_mod.items()))

    return stat_probs, roll_probs_mod, get_cprobs(roll_probs_mod)
