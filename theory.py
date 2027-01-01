theory = '''
### Theory 

Below is the theory behind how stat statistics are calculated.

#### Metrics

Average

$$
\\mu = E[X] = \\frac{1}{n}\\sum_{i=1}^n X_i 
$$

Standard Deviation

$$ 
Var(X) = E\\left[\\left( X - \\mu \\right)^2 \\right] 
$$

$$ 
StandardDeviation = \\sqrt{Var(X)} 
$$

Skewness

$$ 
Skewness(X) = \\frac{E\\left[\\left( X - \\mu \\right)^3 \\right]}{Var(X)^{3/2}}
$$

Kurtosis

$$
Kurtosis(X) = \\frac{E\\left[\\left( X - \\mu \\right)^4 \\right]}{Var(X)^2}
$$

#### Individual Stats

Metrics corresponding to individual stats are defined over all possible rolls. Assuming a dice $D$ has $m$ sides where $s(i)$ is the value on the $i^{th}$ side of $D$, a dice can be represented as the following set:
$$
D_i \\in \\{s_i(1), s_i(2), \\dots, s_i(m)\\}
$$
Now, a specific stat can be represented as an aggregation $f$ of a series of $n$ rolls where dice $D_i$ are each rolled once:
$$
X = \\{ f(v_1,v_2,\\dots,v_n) : v_i \\in D_i \\} 
$$
The number of possible outcomes ($n$):
$$
n = |X| = \\prod_{i=1}^n \\left|D_i\\right| 
$$
The probability of getting a specific stat can be written as:
$$
p_s(i) = \\frac{\\sum \\mathbf{1}_{\\{i\\}}(X)}{n}
$$
Where $\\mathbf{1}_{A}(x)$ is the indicator function defined as

$$
{\\displaystyle \\mathbf {1} _{A}(x):={\\begin{cases}1~&{\\text{ if }}~x\\in A~,\\\\0~&{\\text{ if }}~x\\notin A~.\\end{cases}}}
$$

Different aggregations are possible. Currently, three aggregations are implemented:
* Keep all Rolls: $f(X) =\\sum X$
* Drop Lowest m Rolls: $f(X) = \\sum X - \\sum\\min_m X$
* Drop Highest m Rolls: $f(X) = \\sum X - \\sum\\max_m X$

#### Cumulative Stats

When calculating cumulative stats
$$
Y = \\{ x_0,x_1,\\dots,x_z : x_i \\in X_i \\}
$$
Where there are $z$ stats calculated. For D&D, there are 6 stats rolled, but in the case of dropping lowest or highest stats, extra stats must be rolled. In this case, there are $|Y|$ possible outcomes: 
$$
|Y| = n^z
$$
In the case of 6 stats with 16 possible values (3-18), there are ~16 million possible outcomes. Too big to list! Order doesn't matter, so the outcomes can be grouped into combinations (with replacement).
$$
C_R(n,r) = \\left({n \\choose r}\\right) = \\frac{(n+r-1)!}{r!(n-1)!} 
$$
For 6 stats with 16 possible values, there are 54264 combinations with replacement (better!). 

However, when using combinations, probabilities will need to be adjusted by the permutations for each combination, and roll probabilities of the permutation. With $S$ as the set of all combinations, the number of permutations $h$ can be calculated as:
$$
h(S_i) = n!\\prod_{j=1}^n \\left( \\sum \\mathbf{1}_{\\{j\\}}(S_i) \\right) !^{-1} 
$$
And the probability of specific combination $p_c$ can be calculated as:
$$
p_c(i) = h(S_i) \\prod_{\\forall j \\in S_i} p_s(j) 
$$

Depending on the number of stats rolled, different filters are possible. Currently, five filters are implemented:
* Keep all Stats: $g(Y) = Y$
* Drop Lowest m Stats: $g(Y) = Y - \\min_m Y$
* Drop Highest m Stats: $g(Y) = Y - \\max_m Y$
* Replace Lowest Stat with k: $g(Y) = Y - \\min Y + \\{k\\}$
* Replace Highest Stat with k: $g(Y) = Y - \\max Y + \\{k\\}$

With this, we can now calculate our metrics as:
$$ 
E[g(Y)] = \\sum_{\\forall i \\in S} p_c(i) \\sum g(Y_i)
$$

#### Probabilities of Individual Values And Cumulative Stats

Probabilities of cumulated stats can be calculated by adding the probabilities for all combinations that sum to a specific value.

Additionally, probabilities can be calculated similarly. by adding the probabilities of all combinations containing a roll and normalize for the number of stats in each combination.

These values are plotted.

#### How The App Computes This Quickly

The sums above are exact, but even combinations get slow to list: six stats from 7d6 drop lowest, with one extra stat to drop, already have over 10 million. The app gets the same probabilities without listing them. It walks the possible values from low to high and, at each one, considers how many dice (or stats) $c$ of the $m$ still unplaced land on it:
$$
{m \\choose c} p(v)^c
$$
Because values are placed in sorted order, each one's position shows whether it is dropped or kept, so only the number placed and the running sum need to be remembered.
'''
