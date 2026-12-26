"""Validated finite probability calculations; general noninteger Beta functions are unsupported."""
from dataclasses import dataclass
import math
from statistics import NormalDist

TOLERANCE = 1e-10


class NumericalFailure(ValueError):
    pass


def finite(value, low=None, high=None):
    if type(value) not in {float, int} or not math.isfinite(value) or low is not None and value < low or high is not None and value > high:
        raise ValueError("INVALID_FINITE_VALUE")
    return value


def logsumexp(values):
    values = tuple(values)
    if not values or all(x == -math.inf for x in values):
        return -math.inf
    if any(math.isnan(x) or x == math.inf for x in values):
        raise NumericalFailure("NONFINITE_LOG_MASS")
    maximum = max(values)
    return maximum + math.log(math.fsum(math.exp(x-maximum) for x in values))


def normalize(log_masses):
    z = logsumexp(log_masses)
    if not math.isfinite(z):
        raise NumericalFailure("ZERO_POSTERIOR_SUPPORT")
    result = tuple(x-z for x in log_masses)
    if abs(math.fsum(math.exp(x) for x in result)-1) > TOLERANCE:
        raise NumericalFailure("NORMALIZATION_FAILURE")
    return result


def softplus(x):
    finite(x)
    return max(0.0, x) + math.log1p(math.exp(-abs(x)))


def sigmoid(x):
    finite(x)
    return math.exp(-softplus(-x))


def log_channel(q, difficulty=0.0, signal_probability=1.0):
    finite(q, 0, 1)
    finite(difficulty, -20, 20)
    finite(signal_probability, 0, 1)
    if not 0 < q < 1:
        raise ValueError("INTERIOR_PROBABILITY_REQUIRED")
    z = math.log(q)-math.log1p(-q)-difficulty
    logs = (-softplus(z), -softplus(-z))
    if signal_probability == 1:
        return logs
    if signal_probability == 0:
        return (-math.log(2), -math.log(2))
    return tuple(logsumexp((math.log(signal_probability)+v, math.log1p(-signal_probability)-math.log(2))) for v in logs)


def nonnegative(value):
    if not math.isfinite(value) or value < -TOLERANCE:
        raise NumericalFailure("NEGATIVE_OR_NONFINITE_INFORMATION")
    return max(0.0, value)


def discrete_kl(p_log, q_log):
    if len(p_log) != len(q_log):
        raise ValueError("INCOMPATIBLE_SUPPORT")
    return nonnegative(math.fsum(math.exp(p)*(p-q) for p, q in zip(p_log, q_log) if p != -math.inf))


def entropy(masses):
    masses = tuple(masses)
    if not masses or any(not math.isfinite(p) or p < 0 for p in masses) or abs(math.fsum(masses)-1) > TOLERANCE:
        raise ValueError("INVALID_PROBABILITY_MASS")
    return -math.fsum(p*math.log(p) for p in masses if p)


def finite_information(prior, likelihood_success):
    """Exact two-outcome enumeration over any finite latent support. Never mutates inputs."""
    prior, likelihood_success = tuple(prior), tuple(likelihood_success)
    entropy(prior)
    if len(prior) != len(likelihood_success):
        raise ValueError("INCOMPATIBLE_SUPPORT")
    for p in likelihood_success:
        finite(p, 0, 1)
    prediction = math.fsum(p*l for p, l in zip(prior, likelihood_success))
    gains = []
    for y in (0, 1):
        likelihood = tuple(l if y else 1-l for l in likelihood_success)
        probability = prediction if y else 1-prediction
        if probability <= 0:
            gains.append({"outcome": y, "probability": probability, "kl": 0.0})
            continue
        post = tuple(p*l/probability for p, l in zip(prior, likelihood))
        gain = math.fsum(p*math.log(p/q) for p, q in zip(post, prior) if p)
        gains.append({"outcome": y, "probability": probability, "kl": nonnegative(gain)})
    return {"predictive_probability": prediction, "expected_information_nats": nonnegative(math.fsum(g["probability"]*g["kl"] for g in gains)),
            "predictive_entropy_nats": entropy((prediction, 1-prediction)), "outcomes": gains}


def scores(probability, outcome):
    finite(probability, 0, 1)
    if type(outcome) is not int or outcome not in (0, 1):
        raise ValueError("BINARY_OUTCOME_REQUIRED")
    likelihood = probability if outcome else 1-probability
    loss = (-math.log(probability) if outcome else -math.log1p(-probability)) if likelihood else None
    return {"residual": outcome-probability, "brier": (outcome-probability)**2,
            "surprise_nats": loss,
            "log_loss": loss,
            "reason": None if likelihood else "MODEL_MISMATCH_IMPOSSIBLE_EVENT"}


def wilson(successes, count, level=.95):
    if type(successes) is not int or type(count) is not int or not 0 <= successes <= count:
        raise ValueError("INVALID_BERNOULLI_COUNTS")
    finite(level, .5, .999)
    if not count:
        return None
    z = NormalDist().inv_cdf((1+level)/2)
    p, z2 = successes/count, z*z
    center = (p+z2/(2*count))/(1+z2/count)
    radius = z*math.sqrt(p*(1-p)/count+z2/(4*count*count))/(1+z2/count)
    return (max(0.0, center-radius), min(1.0, center+radius))


@dataclass(frozen=True)
class Beta:
    alpha: int = 2
    beta: int = 2

    def __post_init__(self):
        if type(self.alpha) is not int or type(self.beta) is not int or min(self.alpha, self.beta) <= 0 or self.alpha+self.beta > 200000:
            raise ValueError("POSITIVE_BOUNDED_INTEGER_BETA_REQUIRED")

    @property
    def mean(self):
        return self.alpha/(self.alpha+self.beta)

    @property
    def variance(self):
        a, b = self.alpha, self.beta
        return a*b/((a+b)**2*(a+b+1))

    def update(self, outcome):
        if type(outcome) is not int or outcome not in (0, 1):
            raise ValueError("BINARY_OUTCOME_REQUIRED")
        return Beta(self.alpha+outcome, self.beta+1-outcome)

    def cdf(self, x):
        finite(x, 0, 1)
        if x in (0, 1):
            return float(x)
        a, b = self.alpha, self.beta
        # Finite binomial identity, not a new approximation to the incomplete beta function.
        n = a+b-1
        lower = x >= a/(a+b)
        indices = range(a) if lower else range(a, n+1)
        log_n = math.lgamma(n+1)
        log_tail = logsumexp(log_n-math.lgamma(k+1)-math.lgamma(n-k+1)+k*math.log(x)+(n-k)*math.log1p(-x) for k in indices)
        value = -math.expm1(log_tail) if lower else math.exp(log_tail)
        if not -TOLERANCE <= value <= 1+TOLERANCE:
            raise NumericalFailure("BETA_CDF_RANGE_FAILURE")
        return min(1.0, max(0.0, value))

    def quantile(self, p):
        finite(p, 0, 1)
        if p in (0, 1):
            return float(p)
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo+hi)/2
            if self.cdf(mid) < p: lo = mid
            else: hi = mid
        return (lo+hi)/2

    def kl_from(self, prior):
        a, b, c, d = self.alpha, self.beta, prior.alpha, prior.beta
        log_beta = lambda x, y: math.lgamma(x)+math.lgamma(y)-math.lgamma(x+y)
        # psi(a)-psi(a+b) = -sum(1/k, k=a..a+b-1), cancellation-free at integer arguments.
        first = -math.fsum(1/k for k in range(a, a+b))
        second = -math.fsum(1/k for k in range(b, a+b))
        return nonnegative(log_beta(c, d)-log_beta(a, b)+(a-c)*first+(b-d)*second)

    def summary(self, target=None):
        result = {"type": "beta_integer", "alpha": self.alpha, "beta": self.beta, "mean": self.mean, "variance": self.variance,
                  "credible_interval": [self.quantile(.025), self.quantile(.975)], "credible_level": .95}
        if target is not None:
            finite(target, 0, 1)
            result.update(point_gap=max(0.0, target-self.mean), gap_probability=self.cdf(target),
                expected_shortfall=nonnegative(target*self.cdf(target)-self.mean*Beta(self.alpha+1, self.beta).cdf(target)))
        return result


@dataclass(frozen=True)
class Grid:
    points: tuple[float, ...]
    log_masses: tuple[float, ...]
    base_log_masses: tuple[float, ...]

    @classmethod
    def prior(cls, size=201, alpha=2, beta=2):
        if type(size) is not int or not 21 <= size <= 2001:
            raise ValueError("GRID_SIZE_OUT_OF_BOUNDS")
        Beta(alpha, beta)
        points = tuple((i+.5)/size for i in range(size))
        logs = normalize(tuple((alpha-1)*math.log(q)+(beta-1)*math.log1p(-q) for q in points))
        return cls(points, logs, logs)

    @property
    def masses(self):
        return tuple(math.exp(v) for v in self.log_masses)

    @property
    def mean(self):
        return math.fsum(q*p for q, p in zip(self.points, self.masses))

    def predict(self, difficulty=0.0, signal_probability=1.0):
        return math.exp(logsumexp(w+log_channel(q, difficulty, signal_probability)[1] for q, w in zip(self.points, self.log_masses)))

    def update(self, outcome, difficulty=0.0, signal_probability=1.0, discount=1.0):
        if type(outcome) is not int or outcome not in (0, 1):
            raise ValueError("BINARY_OUTCOME_REQUIRED")
        finite(discount, .9, 1)
        if signal_probability == 0:
            return self
        logs = self.log_masses if discount == 1 else normalize(tuple(discount*x+(1-discount)*p for x, p in zip(self.log_masses, self.base_log_masses)))
        posterior = normalize(tuple(w+log_channel(q, difficulty, signal_probability)[outcome] for q, w in zip(self.points, logs)))
        return Grid(self.points, posterior, self.base_log_masses)

    def information(self, difficulty=0.0, signal_probability=1.0):
        likelihood = tuple(math.exp(log_channel(q, difficulty, signal_probability)[1]) for q in self.points)
        return finite_information(self.masses, likelihood)

    def summary(self, target=None):
        masses, mean = self.masses, self.mean
        def quantile(p):
            total = 0
            for q, mass in zip(self.points, masses):
                total += mass
                if total >= p: return q
            return self.points[-1]
        result = {"type": "finite_q_grid", "grid_size": len(self.points), "mean": mean,
                  "variance": math.fsum(p*(q-mean)**2 for q, p in zip(self.points, masses)),
                  "credible_interval": [quantile(.025), quantile(.975)], "credible_level": .95,
                  "boundary_mass": masses[0]+masses[-1]}
        if target is not None:
            finite(target, 0, 1)
            result.update(point_gap=max(0.0, target-mean), gap_probability=math.fsum(p for q, p in zip(self.points, masses) if q < target),
                expected_shortfall=math.fsum(p*max(0.0, target-q) for q, p in zip(self.points, masses)))
        return result
