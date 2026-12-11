"""Distinct sample scripts: each test project needs its own text, because the originality check
(correctly) blocks a script that repeats an earlier project's wording."""


def _doc(title, lines):
    beats = ["hook", "setup", "build", "turn", "payoff", "cta"]
    return {"title": title, "hook": lines[0], "segments": [{"id": f"seg_{i + 1:03d}", "beat": b, "text": t}
                                                           for i, (b, t) in enumerate(zip(beats, lines))]}


SCRIPTS = {
    "phone": _doc("Why your phone gets warm", [
        "Your phone is warm right now, and it is not broken.",
        "Every app you open makes the chip do millions of tiny jobs each second.",
        "Each job moves electric charge, and moving charge always leaves a little heat behind.",
        "Charging adds more heat, because the battery is storing energy at the same time.",
        "So a warm phone is a busy phone. Give it a break and some air, and it cools down.",
        "Follow for more small mysteries explained."]),
    "bread": _doc("Why old bread goes hard", [
        "That loaf on the counter turned into a brick overnight.",
        "Fresh bread is soft because warm starch soaked up water while baking.",
        "As it cools, the starch slowly packs back into tight crystals and squeezes the water out.",
        "The strange part is that a fridge makes this faster, not slower.",
        "A quick warm-up in the oven loosens those crystals, and the bread softens again for a while.",
        "Save this for your next stale sandwich."]),
    "ice": _doc("Why ice floats", [
        "Almost every solid sinks in its own liquid, but ice refuses.",
        "When water freezes, its molecules lock into a roomy, open pattern.",
        "That open pattern takes up more space, so a cube weighs less than the same space of liquid water.",
        "If ice sank, lakes would freeze from the bottom up and fish would have nowhere to go.",
        "So that floating cube in your glass is quietly keeping rivers alive all winter.",
        "Follow for one more odd fact tomorrow."]),
    "yawn": _doc("Why yawns spread", [
        "Watch someone yawn and you will probably yawn too.",
        "Nobody is completely sure why, but there are a few good guesses.",
        "One idea is that yawning cools the brain a little when it starts to run warm.",
        "Another is social: we copy the faces of people we feel close to, often without noticing.",
        "Dogs even catch yawns from their owners, which makes the copying idea hard to ignore.",
        "Did you yawn while watching this one?"]),
    "sky": _doc("Why sunsets turn orange", [
        "At noon the sky is blue, yet at dusk it glows orange.",
        "Sunlight carries every colour mixed together into plain white light.",
        "Air scatters the blue part sideways much more than the red part.",
        "At sunset the light crosses far more air, so most of the blue is scattered away before it reaches you.",
        "What is left for your eyes is the warm red and orange end of the light.",
        "Share this with someone who loves a good sunset."]),
    "tea": _doc("Why tea leaves sink", [
        "Drop loose tea into hot water and the leaves float at first.",
        "Dry leaves hold tiny pockets of air between their curled edges.",
        "Hot water slowly pushes into those pockets and pushes the air out.",
        "Once a leaf is soaked through, it is heavier than the water around it.",
        "So sinking leaves are a quiet sign that your tea is ready to drink.",
        "Follow for more kitchen science."]),
    "kite": _doc("Why kites need wind", [
        "A kite on a still day just lies on the grass.",
        "Moving air pushes against the tilted face of the kite.",
        "That push splits into lift going up and drag going back along the string.",
        "The string holds the kite at an angle, so the lift wins and it climbs.",
        "No wind means no push, which is why runners fake a breeze by sprinting.",
        "Share this before your next windy afternoon."]),
}
