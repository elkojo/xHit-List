# Scoring small repos

For repos found by `scout.py`: under 150 stars, open licence, at least three outside
people. The question is not "is this good?" but "is it worth **your** evening?"

Between two levels, take the lower benefit and the higher cost.

## Verdict: pick one

- **`use`**: it works today and does something you would otherwise pay for or lack.
- **`contribute`**: a clear missing piece that one developer with AI agents could add.
- **`take_over`**: the maintainer went quiet or is asking for help, and people still want it.

`first_step` says what to do in the first hour: an issue to answer, a command to run,
a pull request to revive. "Look at the code" is not a first step.

## Benefits (1 to 5)

| | 1 | 3 | 5 |
|---|---|---|---|
| `potential` | a nicety for a few | solves a recurring problem for a defined group | could become the default open option in its field |
| `opening` | finished, or closed to outsiders | open issues you could take | an obvious gap or vacant seat, and a maintainer who answers |
| `usability` | builds from source with effort | installs, with rough edges | released, documented, usable today |
| `proof` | only the three-outsider minimum | several outsiders with real questions | outsiders ship fixes, or it is discussed elsewhere |

`proof` comes from people outside the project. Stars, commit counts and the README's
own claims are not proof.

## Costs

- **`effort`** (1 to 5): the cost of the verdict, not of the whole project. 1 is an
  evening, 2 two weeks, 3 two months, 4 six months, 5 longer. Installing something is 1.
  Taking over a real codebase is rarely below 3.
- **`risk`** (0 to 5): 0 none; 2 one maintainer or a young codebase; 3 an API somebody
  could close; 4 security or money at stake without review; 5 legally exposed. A wallet,
  VPN or encryption tool without independent review is at least 3.

## AI-built repos

Label them, do not punish them. `generated` when the pace is impossible for people or
the README says so; `assisted` when agent files are present; otherwise `none`. The label
is shown to the reader. High commit counts earn nothing on any axis.

## Leave out

Anything whose purpose is attack, evasion or piracy; token launches and trading bots;
thin wrappers around a paid API; projects that ask for seed phrases, private keys or
identity documents without good reason.

## The formula

```
gem = (2·potential + 2·opening + usability + proof) / (effort + risk/2)
```

Computed by `render.py`, never written by hand. It is not comparable with `xhit`.

Effort divides, so a take-over scores below something you only install. An edition
therefore holds seats for the best of every theme and the best four of each verdict
before it fills up by gem.
