# Player-experience evidence

What is known about why games feel good, how to measure it, and where reward design turns
harmful. Each claim carries a strength label and the source that was opened to check it
(December 2026). Read the section you need; cite the source, not this file, in a design
document.

Contents: strength labels · constructs · questionnaires · telemetry · rewards and ethics ·
rules and enforcement · motivation models · myths

## Strength labels

- **Strong**: large randomized experiments, meta-analyses, large objective telemetry, or binding
  legal decisions.
- **Moderate**: a single peer-reviewed study, a validated instrument, official guidance.
- **Weak**: practitioner talks, books, position papers, small samples, conceptual taxonomies.
- **Contested**: a popular claim the evidence does not support as stated.

## Constructs

**Needs (self-determination theory).** Felt autonomy and competence during play went with
enjoyment and preference for a game across four studies; in an MMO sample autonomy, competence
and relatedness each predicted enjoyment and intent to keep playing. Moderate: small student
samples plus a self-selected, mostly male survey. Ryan, Rigby & Przybylski 2006, Motivation and
Emotion 30, doi:10.1007/s11031-006-9051-8. A review of 110 games-HCI papers found SDT mostly used
as description, and mappings of single game elements to single needs called dubious (Tyack &
Mekler 2020, CHI, doi:10.1145/3313831.3376723; moderate). Need *frustration* is a separate
construct from low satisfaction (BANGS, below).

**Playtime and wellbeing.** Six weeks of publisher telemetry for 38,935 players of 7 games, linked
to three survey waves: an extra hour a day changed affect by about zero, while intrinsic
motivation went with higher and extrinsic with lower wellbeing. Strong. Vuorre, Johannes,
Magnusson & Przybylski 2022, R. Soc. Open Sci. 9:220411,
https://pmc.ncbi.nlm.nih.gov/articles/PMC9326284. An earlier study with EA and Nintendo telemetry
found a small positive link (Johannes, Vuorre & Przybylski 2021, R. Soc. Open Sci.,
doi:10.1098/rsos.202049; moderate).

**Challenge and flow.** Two online experiments with about 10,000 and 70,000 players of an
educational maths game: easier versions were played longer almost everywhere, and the most
engaging versions taught least. Strong, but for an educational game. Lomas et al. 2013, CHI,
doi:10.1145/2470654.2470668. Telemetry from Rayman Legends and The Division: harder levels went
with less quitting, increasingly so later in the game; sharp early spikes hurt retention in
Rayman, where failure reads as lack of skill; observed failure rates sat mostly at 15–30 %.
Moderate, correlational. Allart et al. 2017, FDG, doi:10.1145/3102071.3102085. GameFlow
(Sweetser & Wyeth 2005, doi:10.1145/1077246.1077253) is an expert-review heuristic with eight
elements, validated only on two strategy games; weak as evidence that flow causes enjoyment.

**Curiosity.** Curiosity arises from noticing a gap in what one knows, grows with the chance of
closing it and needs some existing knowledge (Loewenstein 1994, Psychological Bulletin 116;
moderate, not games). The Player Uncertainty in Games Scale has five factors, including
exploring to resolve uncertainty (Power et al. 2019, IJHCI, doi:10.1080/10447318.2018.1507161;
moderate).

**Feedback and juice.** Four builds of one action RPG (N=3,018): no juice and extreme juice both
scored lower than medium and high on play time, experience, motivation and performance. Strong,
one game. Kao 2020, Entertainment Computing 34:100359, doi:10.1016/j.entcom.2020.100359.
Visual embellishment raised appeal in every tested game but competence only sometimes (Hicks et
al. 2019, CHI PLAY, doi:10.1145/3311350.3347171; moderate). Juicy feedback raised ratings while
performance dropped in a preliminary study (Juul & Begy 2016; weak).

**Onboarding.** Eight tutorial designs, three games, over 45,000 players: tutorials raised play
time up to 29 % and progress up to 75 % only in the complex, unconventional game, and were
negligible in the others; on-demand help even hurt in one game. Strong, casual web games.
Andersen et al. 2012, CHI, https://grail.cs.washington.edu/projects/game-abtesting/chi2012/chi2012.pdf.
Reviews and interviews about first hours suggest intrigue and information keep players as much as
moment-to-moment fun (Cheung, Zimmermann & Nagappan 2014, CHI PLAY; weak–moderate).

**Fairness and adjustment.** Players judged odds by feel: Civilization Revolution testers accepted
losing at 2:1 but not at 20:10 (Sid Meier, GDC 2010, reported by Game Informer; weak, anecdote).
Most players preferred choosing difficulty themselves, though automatic adjustment did not
noticeably change the overall experience (Smeddinck et al. 2016, CHI; moderate). No
peer-reviewed experiment on perceived fairness of displayed odds was found.

**Failure.** Juul's "paradox of failure" (The Art of Failure, MIT Press; weak, theory). Gilleade
& Dix 2004 separate frustration with the controls from frustration with the challenge and warn
that easing after failure removes satisfaction for players who want challenge (ACE '04; weak).
A small playtest of Kane & Lynch 2 tied quick repeated deaths with faster movement and less
progress to frustration, while noting other frustrated players behaved differently (Drachen,
Canossa & Sørensen 2013, in Game Analytics, Springer, doi:10.1007/978-1-4471-4769-5_14;
weak–moderate).

**Social play.** Cooperation and interdependence each improved the experience and closeness
between paired strangers, interdependence through more conversation (Depping & Mandryk 2017,
CHI PLAY, doi:10.1145/3116595.3116639; moderate).

**Accessibility.** The Game Accessibility Guidelines list difficulty choice as basic and assist
modes, mid-game difficulty changes and failure-free practice as intermediate
(https://gameaccessibilityguidelines.com/full-list/). Xbox Accessibility Guideline 108 recommends
difficulty that changes at any time without losing progress
(https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/108).
Cairns et al. 2019 separate access to controls from enablement to meet the challenge (IJHCS 131,
doi:10.1016/j.ijhcs.2019.06.010). Celeste's Assist Mode (game speed, stamina, invincibility) is
the usual documented example. All weak as experiments, strong as practice.

**Behaviour plus self-report.** Microsoft's TRUE system paired event logging with attitudinal and
contextual data because logs alone cannot say why (Kim et al. 2008, CHI,
doi:10.1145/1357054.1357126; weak–moderate). The Game Analytics chapter above makes the same
point about deaths: metrics show what players do, not what they feel.

## Questionnaires

| Instrument | Measures | Items, scale | Validation | Licence | Use when |
|---|---|---|---|---|---|
| BANGS (Ballou et al. 2024, IJHCS 103289) | Satisfaction and frustration of autonomy, competence, relatedness | 18, 7-point | 5 studies, N=1,246; weaker autonomy frustration | Paper CC BY 4.0, authors call it free; the CSDT site asks permission for commercial use and no longer recommends it | Need satisfaction and frustration in one session or over time |
| PENS (Ryan et al. 2006) | Competence, autonomy, relatedness, presence, intuitive controls | 21, 7-point (secondary source) | Largely supported (Johnson et al. 2018) | Academic use free; commercial use needs CSDT permission; rights trace to Immersyve | Comparing with older SDT studies |
| PXI (Vanden Abeele et al. 2020, IJHCS 135) | 5 functional (control, challenge, progress feedback, goals and rules, audiovisual) and 5 psychosocial (meaning, immersion, mastery, curiosity, autonomy) | 30 (+3 enjoyment), 7-point | 5 studies, N=529 | Open access CC BY 4.0 | Linking design qualities to experience |
| miniPXI (Haider et al. 2022, CHI PLAY) | One item per PXI construct plus enjoyment | 11, 7-point (-3..3) | 9 of 11 constructs valid; test-retest poor for immersion, challenge, mastery, fair for enjoyment (Haider et al. 2024) | Green open access; licence of the ACM version not verified | Short check after a session; enjoyment item at a break |
| GEQ (IJsselsteijn, de Kort & Poels 2013) | 7 components (core), plus in-game, social and post-game modules | 33 core, 14 in-game; 0–4 | No published validation by its authors; 7 factors not supported (Law, Brühlmann & Mekler 2018, N=633) | Readable; author copyright, no commercial use | Only to compare with older studies, with caution |
| UPEQ (Azadvar & Canossa 2018, FDG) | Autonomy, competence, relatedness | 21 | Predicted playtime and group play in The Division; structure questioned (Kayser et al. 2021) | Not verified | Industry SDT measure tied to telemetry |
| Flow State Scale-2 / Dispositional Flow Scale-2 (Jackson & Eklund 2002) | 9 flow dimensions | 36, short 9, core 10 | Established in sport | Paid per administration (Mind Garden), research use only | Flow studies with budget |
| Flow Short Scale (Rheinberg, Vollmeyer & Engeser 2003) | Fluency and absorption, plus worry | 10 + 3 | Flow peaked at medium difficulty in a game study | CC BY-SA 4.0 (ZPID Open Test Archive) | Free flow measure |
| IEQ (Jennett et al. 2008) and IEQ-SF (Cutting et al. 2025) | Immersion: involvement, dissociation, challenge, control | 31; short form 11 | Authors advise against using it to compare designs within one game | Short form manuscript CC BY 4.0 | Immersion research |
| EGameFlow (Fu, Su & Yu 2009) | 8 GameFlow dimensions for learning games | not verified | 166 students | not verified | E-learning games |

GameFlow itself is a checklist for expert review, not a player questionnaire. Ratings are
ordinal: Yannakakis & Martínez 2015 (Frontiers in ICT, doi:10.3389/fict.2015.00013, a
perspective piece) argue for rankings and non-parametric statistics. Questions built into the
game kept presence (d=1.27) and enjoyment (d=1.00) higher than an overlay questionnaire during
play (Frommel et al. 2015, CHI PLAY, doi:10.1145/2793107.2793130; moderate, N=61, one game).

## Telemetry

- Total playtime fits a Weibull distribution across five action games with over 250,000 players,
  and early playtime predicts when players stop (Bauckhage et al. 2012, CIG,
  doi:10.1109/CIG.2012.6374148). Moderate for retention, weak for enjoyment.
- Generic session features predict churn with high accuracy in free-to-play games (Hadiji et al.
  2014, CIG, doi:10.1109/CIG.2014.6932876). Free currency given to players predicted to churn did
  not reduce churn in an A/B test (Runge et al. 2014, CIG, doi:10.1109/CIG.2014.6932875). Strong
  for prediction, weak for diagnosis.
- Death heatmaps and help requests per puzzle located problems in Tomb Raider: Underworld; Halo 3
  playtests recorded where and how fast players died (Drachen, Canossa & Sørensen 2013; Microsoft
  Halo 3 testing notes, https://learn.microsoft.com/en-us/archive/blogs/ewan/the-process-of-testing-halo3).
  Strong for location; the authors state metrics cannot tell how the player feels.
- Time to first success, chosen retries, idle share and pace against par have no validation
  study behind them; treat them as design heuristics to compare builds.

## Rewards and ethics

- **Schedules.** Ratio schedules raise response rates in animals (Baum 1993, JEAB,
  doi:10.1901/jeab.1993.59-245; strong for animals). In human choice the persistence effect of
  partial reinforcement is small and turns negative when attractive alternatives exist (Hochman
  & Erev 2013, Psychonomic Bulletin & Review; moderate). In a game, variable-ratio and fixed-ratio
  rewards did not differ in enjoyment, play time or wish to play again; fitting the rate to the
  player mattered (Nagle et al. 2014, Int. J. Serious Games; moderate).
- **Dopamine.** Dopamine drives wanting, not liking: pleasure reactions survived near-total
  dopamine depletion in rats (Berridge & Robinson 1998, doi:10.1016/s0165-0173(98)00019-8;
  strong). "Variable rewards hack dopamine" goes beyond the data.
- **Loot boxes.** Spending on loot boxes correlates with problem gambling: r≈0.26 across 15
  studies (Garea et al. 2021, Int. Gambling Studies, doi:10.1080/14459795.2021.1914705) and r=.27
  in a systematic review (Spicer et al. 2022, New Media & Society,
  doi:10.1177/14614448211027175). Strong for association, not cause: a lab experiment found no
  effect on later risk-taking (D'Amico et al. 2022, Sci Rep) and a 6-month study found spending
  preceded starting to gamble (Palmer, Brooks & Clark 2025, BMC Psychology). The first large
  survey (Zendle & Cairns 2018, PLoS ONE, N=7,422) was self-selected and correlational.
- **Dark patterns.** Zagal, Björk & Lewis 2013 (FDG) name temporal (grinding, playing by
  appointment), monetary (pay to skip, pre-delivered content, monetized rivalries) and social
  capital (social pyramid schemes, impersonation) patterns; weak as evidence, useful as a review
  list. Players described 35 unfair monetisation techniques in 8 domains (Petrovskaya & Zendle
  2022, J. Business Ethics, doi:10.1007/s10551-021-04970-6; moderate). Patents describe purchase
  systems that track behaviour to adjust offers (King et al. 2019, Computers in Human Behavior;
  weak–moderate, patents are not deployments).
- **Loss aversion and streaks.** The average loss-aversion coefficient is about 2 across 607
  estimates, with wide variation by context (Brown et al. 2024, J. Economic Literature; strong
  for the average), and its generality is debated (Gal & Rucker 2018; contested). A broken streak
  lowers later engagement more than the behaviour itself explains, less so when the streak can be
  repaired (Silverman & Barasch 2023, J. Consumer Research; moderate, apps not games).
- **Stopping cues.** Pop-up messages in gambling had medium short-term effects with high
  heterogeneity (Bjørseth et al. 2021, Front. Psychiatry; moderate); no game-specific study of
  break reminders was found.

## Rules and enforcement

- FTC v. Epic Games, 19 December 2022: $275M COPPA penalty and $245M refunds for confusing
  purchase buttons, unauthorised children's purchases, account locks after disputes and voice
  chat on by default for minors (https://www.ftc.gov; strong).
- FTC and HoYoverse (Genshin Impact), 17 January 2025: $20M; the order requires parental consent
  for loot box purchases under 16, odds and exchange-rate disclosure and a real-money purchase
  option (strong, proposed order at announcement).
- EU CPC Network key principles on in-game virtual currencies, March 2025: clear real prices, no
  hidden costs, respect for withdrawal rights and for children (moderate, guidance).
- Belgian Gaming Commission 2018: paid loot boxes in three games met the legal elements of
  gambling under the existing 1999 law (moderate, regulator analysis, not a new statute).
- PEGI, criteria changed June 2026: paid random items rate 16 (18 for social casino); pressure
  to play rates 7; losing rewards for not returning rates 12 (https://pegi.info/what-do-the-labels-mean).
- ESRB "In-Game Purchases (Includes Random Items)" since April 2020.
- Apple App Store Review Guideline 3.1.1: disclose odds before purchase. Compliance among UK
  top-grossing iPhone games was 64 % (Xiao, Henderson & Newall 2023, PLoS ONE).
- UK: industry principles from July 2023 (parental controls for under-18 paid loot boxes, odds,
  refunds); the DCMS evaluation of 4 December 2026 found them not fully effective.

## Motivation models

- Bartle 1996 grew from a discussion among MUD administrators; Bartle himself calls it not
  rigorous (https://mud.co.uk/richard/hcds.htm). Weak.
- Yee 2006 (CyberPsychology & Behavior, about 3,000 MMO players) found achievement, social and
  immersion components that barely correlate (r<.10): motivations do not trade off as types.
  Moderate.
- Quantic Foundry's Gamer Motivation Profile (12 motivations, 6 clusters) is commercial and not
  openly documented for researchers (Király et al. 2022, J. Behav. Addict.). Weak–moderate.
- Hamari & Tuunanen 2014 reduce player typologies to seven dimensions; the Hexad scale (Tondello
  et al. 2016) is validated for gamification, not games. Moderate.
- Use them as continuous dimensions for audience research; never sort a player into one type.

## Myths

| Myth | What the evidence says |
|---|---|
| Fun peaks at a 50 % success rate | Easier versions were played longer (Lomas 2013); failure rates in two commercial games sat mostly at 15–30 % (Allart 2017). |
| More hours means happier (or harmed) players | Playtime had about zero effect on wellbeing (Vuorre 2022). |
| Dopamine is pleasure | Dopamine is wanting, not liking (Berridge & Robinson 1998). |
| Variable rewards are proven to maximise engagement | No difference from fixed rewards in a game (Nagle 2014). |
| Loot boxes cause problem gambling | Consistent association, causal evidence mixed (Garea 2021, D'Amico 2022). |
| Losses always weigh twice | An average with wide variation, and debated (Brown 2024, Gal & Rucker 2018). |
| Every game needs a tutorial | Only the complex game benefited (Andersen 2012). |
| More juice is better | Extreme juice did as badly as none (Kao 2020). |
| Death heatmaps show frustration | They show where, not how it felt (Drachen et al. 2013). |
| The GEQ is a validated 7-factor scale | Not supported (Law et al. 2018). |
| Flow scales are free | FSS-2/DFS-2 are paid; the Flow Short Scale is free. |
| Bartle types are validated player types | Not rigorous by its author's account; motivations are independent (Yee 2006). |
| Publishing odds fixes loot boxes | Compliance and findability are poor (Xiao 2023); odds do not address harm. |
| Epic's $520M was a loot box fine | COPPA and dark-pattern billing (FTC 2022). |
