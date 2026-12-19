# Approaches and evidence

What each adaptive approach does, where it shipped or was studied, and how strong the source
is. Read it when choosing an approach, explaining one to a designer, or checking a claim before
repeating it. Checked 2026-12-19.

Contents: how to read the labels · research systems · pacing directors · performance-based
directors in shipped games · visible rank · hidden forgiveness · offers of help and assist
options · catch-up items · engagement-optimised systems · rating maths · machine-learning DDA ·
player perception · flow and target rates · claims with no primary source

## How to read the labels

- **Primary:** read in the paper, the developer's own talk, post, manual or code.
- **Developer, reported:** a developer quoted by a journalist; the wording is the outlet's.
- **Anecdote:** community data-mining, wikis or a developer remark with no detail. Do not build
  numbers on it.

## Research systems

- **Hamlet** (Hunicke and Chapman, "AI for Dynamic Difficulty Adjustment in Games", 2004;
  primary, [PDF](https://users.cs.northwestern.edu/~hunicke/pubs/Hamlet.pdf)). Libraries inside
  the Half-Life engine that watch game statistics, model damage over time as a Gaussian, and
  estimate the chance that the player's health runs out ("a crude indicator", in the authors'
  words). When the player is predicted to be flailing, it intervenes. *Reactive* actions change
  entities already in play (attack accuracy and damage, weapon strength, health); *proactive*
  actions change what has not spawned yet (type, spawn order, health, accuracy, items carried).
  Example policies hold the player around half health, or keep them fighting from low health.
  The paper has no player study.
- **The follow-up** (Hunicke, "The case for dynamic difficulty adjustment in games", ACE 2005,
  DOI 10.1145/1178477.1178573) reports a player study; its full text was not readable here, so
  its numbers are not repeated in this skill.

## Pacing directors

- **Left 4 Dead** (Michael Booth, Valve, "The AI Systems of Left 4 Dead"; primary,
  [slides](https://steamcdn-a.akamaihd.net/apps/valve/2009/ai_systems_of_l4d_mike_booth.pdf)).
  Each survivor has an emotional intensity that rises with damage taken, being incapacitated or
  pulled off a ledge, and with nearby infected dying (more when closer), and decays toward zero
  while no infected engage them. The director reads the highest survivor's value and cycles:
  *build up* at full threat population until intensity peaks; *sustain peak* for 3-5 s; *peak
  fade* at minimal population until intensity drops; *relax* for 30-45 s or until the team has
  travelled far enough. Bosses are not paced. The slides state that the algorithm changes
  pacing, not difficulty: the amplitude stays, the frequency changes.
- **Alien: Isolation** (developer, reported: Tommy Thompson's write-up of Andy Bray's talk,
  [Game Developer, 2017](https://www.gamedeveloper.com/design/the-perfect-organism-the-ai-of-alien-isolation)).
  A director that knows where the player is sends the alien toward the general area, never the
  exact spot; a menace measure built from proximity and sight sends the alien away into the
  vents when it peaks. The talk itself could not be read.

## Performance-based directors in shipped games

- **Crash Bandicoot** (primary: Jason Rubin in Andy Gavin's
  [Making Crash Bandicoot, part 6](https://all-things-andy-gavin.com/2011/02/07/making-crash-bandicoot-part-6/)).
  Players who die repeatedly get an Aku Aku mask at the start, a boulder that slows a little
  each time, and a fruit crate that turns into a continue point. The stated rule: help weaker
  players without changing the game for better ones. The post gives no death counts.
- **Max Payne** (primary: the PC manual,
  [archive.org](https://archive.org/download/max-payne-manual/Max_Payne_Manual_djvu.txt)). The
  default mode uses a self-adjusting skill level: enemies change behaviour and performance with
  how the player is doing. The manual does not support claims of dynamic auto-aim.
- **SiN Episodes: Emergence** (developer, primary interview: Tom Mustaine, Ritual,
  [Ain't It Cool News, 2006](https://legacy.aintitcool.com/node/23404)). The Personal Challenge
  System gives enemies helmets and then armour if the player keeps landing headshots, makes them
  use grenades against players who hide, and makes them miss more against weaker players.
- **Resident Evil 4** (anecdote). A hidden rank is widely described from community data-mining;
  [Engadget](https://www.engadget.com/2015-06-03-resident-evil-4-difficulty.html) notes Capcom
  never confirmed it. The closest Capcom statement is about the Resident Evil 2 remake
  (producer, reported, E3 2018): its standard difficulty adjusts to performance.

## Visible rank

- **Zanac** (primary: the NES manual,
  [archive.org](https://archive.org/download/NESManuals/Zanac%20%28USA%29_text.pdf)). Automatic
  level control changes enemy strength and numbers with the player's attack pattern and skill;
  heavy rapid fire raises it, destroying a fortress lowers it.
- **God Hand** (primary: the US manual). A gauge rises as the player deals damage and falls as
  they take it; enemies get tougher and stage bonuses larger at higher levels. The level names
  and range differ between sources.
- **Battle Garegga** (primary that rank exists: M2's
  [official page](https://m2stg.com/en/battle-garegga/ps4/system.php), whose re-release lets
  players fix, slow or disable rank and show a rank graph). What raises rank, and players losing
  lives on purpose to lower it, are community documentation (anecdote,
  [shmups wiki](https://shmups.wiki/library/Battle_Garegga)), but they are the clearest example of
  players exploiting adaptation.

## Hidden forgiveness

- **Coyote time and jump buffering** (primary: Maddy Thorson,
  [Celeste & Forgiveness](https://maddymakesgames.com/articles/celeste_and_forgiveness/index.html),
  with the released [Player.cs](https://github.com/NoelFB/Celeste/blob/master/Source/Player/Player.cs)
  using a 0.1 s jump grace time). Also half gravity at the jump peak, wall-jump leniency and
  corner correction. Thorson notes none of these were invented for Celeste.
- **Invincibility after a hit** is described in the 1985 Super Mario Bros. manual (Mario
  flickers and cannot be hurt). No developer statement of its purpose was found.
- **Streak breakers.** Developer, reported: Firaxis' Anand Gupta
  ([PCGamesN, 2013](https://www.pcgamesn.com/secret-dice-rolls-xcom-enemy-within)) on XCOM: on
  Easy and Normal a run of misses is broken (on Easy, three misses guarantee the fourth hits);
  not on Classic and above. Jake Solomon
  ([Game Developer, 2016](https://www.gamedeveloper.com/design/jake-solomon-explains-the-careful-use-of-randomness-in-i-xcom-2-i-))
  says the displayed odds favour the player at lower difficulties. Sid Meier's GDC 2010 keynote
  (reported by [Shacknews](https://shacknews.com/article/62807/sid-meier-and-rob-pardo)) describes
  changing Civilization Revolution's combat maths so players win more at favourable odds, then
  taking earlier battles into account after streaks of losses. Valve's Dota 2 6.87 notes say
  evasion uses a "pseudo-random distribution" ([dota2.com/687](https://www.dota2.com/687)).
- **Attack limits and tells** (developer anecdotes collected by Kotaku from a 2017 thread,
  [link](https://kotaku.com/game-developers-explain-some-of-their-favorite-ways-to-1798749279)):
  Half-Life letting only two enemies attack at once; Keep Talking and Nobody Explodes scaling
  distractions with how well the team is doing.
- **Aim assist** (developer, reported: Halo's Jaime Griesemer in a 2017 oral history) was
  deliberately hidden from the player.

## Offers of help and assist options

- **Super Guide** (primary: Iwata Asks, New Super Mario Bros. Wii,
  [page 6](https://iwataasks.nintendo.com/interviews/wii/nsmb/0/5)). The guide block appears
  after eight lost turns in a level; an earlier version used three.
- **Celeste Assist Mode** (primary for the options: the released source has infinite stamina,
  infinite dashes and invincibility; game speed in 10 % steps from 50 % is reported by
  AbleGamers). The menu text changed in 2019 from reducing the game's difficulty to fitting the
  player's needs; Thorson said the old wording undermined the mode (developer, reported, VICE).
- **Super Mario Odyssey Assist Mode** (primary,
  [Nintendo UK](https://www.nintendo.com/en-gb/supermarioodyssey)): more damage before losing a
  life, health recovered by standing still, guiding arrows, switchable at any time.
- **Hades God Mode** (primary: Supergiant's patch notes for Patch 032: tougher at once, tougher
  after each death). The 20 % start, 2 % per death and 80 % cap come from an interview
  (developer, reported, Inverse 2021).
- **The Last of Us Part II** (primary,
  [PlayStation Blog, 2020](https://blog.playstation.com/2020/06/09/the-last-of-us-part-ii-accessibility-features-detailed)):
  over 60 accessibility settings, five presets plus Custom, separate Player, Enemies, Allies,
  Stealth and Resources settings, and options such as skipping puzzles.
- **Guidelines.** [Game Accessibility Guidelines](https://gameaccessibilityguidelines.com/full-list/):
  offer a wide choice of difficulty levels; allow difficulty to change during play, through
  settings or adaptive difficulty; an option to adjust game speed; a way to bypass gameplay that
  is not the core mechanic. [Xbox Accessibility Guideline 108](https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/108):
  several presets, change at any time without losing progress, separate mechanics or assists,
  an ultra-low setting, and no names that put the player down.
- **Naming** (developer, reported, Kotaku 2025): a Soulslike team renamed its Easy setting after
  players said they would rather quit than pick it.

## Catch-up items

- **Mario Kart** (primary: Nintendo's 2017 Super Mario Kart developer interview). Lightning was
  designed for upsets and tends to go to the player in last place; the team balanced item odds
  by position. No Nintendo source was found for computer racers speeding up to stay close.

## Engagement-optimised systems

- **EA's DDA** (Xue et al., WWW 2017 Companion, DOI 10.1145/3041021.3054170; abstract read).
  Progression is a probabilistic graph and difficulty is chosen to maximise time in it; up to
  9 % more engagement across several games, neutral for monetisation. A later EA paper (Kolen et
  al., IAAI-18) reports about 7 %.
- **EOMM** (Chen et al., [arXiv 1702.06820](https://arxiv.org/pdf/1702.06820)). Matchmaking that
  minimises predicted churn; players were likelier to quit after repeated losses. The authors
  note the objective could be switched to spending.
- **Activision** holds US patent 9,789,406 B2 (2017) on matchmaking that drives purchases;
  a patent does not show that a game used it.

## Rating maths

- **Elo:** expected score is logistic in the rating gap; a result moves the rating by K times
  (score − expected). FIDE's own regulations use a lookup table, cap the gap, and lower K as a
  player gains games and rating ([FIDE handbook](https://handbook.fide.com/chapter/B022024)).
- **Glicko** (Glickman 1999, [paper](http://www.glicko.net/research/glicko.pdf)): every rating has
  a rating deviation; games shrink it, time away grows it, and Elo is the case with no
  deviation. Glicko-2 adds a volatility term.
- **TrueSkill** (Herbrich, Minka and Graepel, NIPS 2006,
  [paper](https://papers.nips.cc/paper_files/paper/2006/file/f44ee263952e65b3610b8ba51229d1f9-Paper.pdf)):
  a mean and a deviation per player, prior 25 and 25/3; leaderboards use mean − 3 × deviation
  so a new player is not ranked on luck.
- **This skill's estimator** treats each attempt as a game between the player and the level:
  a logistic expected success, an Elo-style update, and a step that shrinks with evidence and
  grows again with `forget()`, in the spirit of Glicko's deviation. It needs the difficulty
  units of different levels to mean roughly the same thing; when they do not, use per-level
  bounds and call `forget()` on a level change.

## Machine-learning DDA

- Monte Carlo tree search opponents for a fighting game that aim for a near-even health
  difference at the end of a fight (Demediuk et al., CIG 2017, DOI 10.1109/CIG.2017.8080415;
  abstract read).
- Reinforcement-learning opponents that pick actions from an estimate of the player's skill
  (Andrade et al., IAT 2005, DOI 10.1109/IAT.2005.52; not read).
- Learned models need data and are hard to bound; keep them as the estimator and leave the
  guards (bounds, hysteresis, cooldown, logging) in plain code.

## Player perception

- **Placebo** (Denisova and Cairns, CHI PLAY 2015,
  [PDF](https://www-users.york.ac.uk/~pc530/pubs/Denisova2_CHIPLAY15.pdf)): players of Don't
  Starve told that an adaptive AI was present reported more immersion, with no adaptation in
  either condition (studies of 21 and 40 players).
- **Choice** (Smeddinck et al., CHI 2016,
  [PDF](https://www.cs.mcgill.ca/~jeromew/data/COMP766/CHI2016/p5595-smeddinck.pdf)): menu
  choice, choice embedded in play, and automatic adjustment differed only in perceived autonomy;
  most players said they prefer choosing.
- **Overconfidence** (Constant and Levieux, CHI 2019, DOI 10.1145/3290605.3300693; abstract read):
  with DDA, players' bets showed overconfidence compared with random difficulty.
- **Flow by choice** (Jenova Chen, "Flow in Games (and Everything Else)", CACM 2007,
  [PDF](https://khoury.northeastern.edu/~lieber/courses/csu670/f08/materials/p31-chen-flow-in-games.pdf)):
  players differ in their flow zone, so offer choices inside the core activity; in flOw, eating
  one colour of food moves the player deeper and harder, another shallower.

## Flow and target rates

- Flow needs clear goals, immediate feedback and a challenge matched to skill (Csikszentmihalyi,
  as summarised by Chen).
- The "85 % rule" (Wilson et al., Nature Communications 2019,
  [article](https://pmc.ncbi.nlm.nih.gov/articles/PMC6831579)) is the error rate that maximises
  learning speed for a binary task learned by gradient descent (about 15.9 % errors under
  Gaussian noise). It is not a measure of enjoyment and does not set `target_success`.

## Claims with no primary source

Do not repeat these as fact: RE4's 1-10 rank table; Crash Bandicoot death thresholds; Super Mario
Odyssey's exact assist health; Hades' 20/2/80 figures outside the interview; computer racers
speeding up in Mario Kart; Halo's "bullet magnetism" as a Bungie term; BioShock enemies'
first shots always missing; weighted last slivers of health in Assassin's Creed or Doom; the
Dota 2 pseudo-random formula and its origin; Max Payne's dynamic auto-aim.
