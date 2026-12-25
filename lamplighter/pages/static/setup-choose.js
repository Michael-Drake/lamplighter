// Which of the strings found become trees. Strings nearby answer a search too, a neighbor's among them, so only a string
// that is the only one is ticked for the person; with more, each waits to be chosen.

// cards: {use: its tick, chosen: whether the person ticked it, typed its address or filled in its fields}.
// others: how many more strings answered that could not be read.
export function tickTheOnly(cards, others) {
  const alone = cards.length + others === 1;
  cards.forEach(function (c) { if (!c.chosen) c.use.checked = alone; });
}
export function taken(cards) { return cards.filter(function (c) { return c.use.checked; }); }
// What to say beside "Found 2 strings.", or nothing.
export function toTick(cards, others) {
  if (!cards.length || cards.length + others === 1 || taken(cards).length === cards.length) return "";
  return taken(cards).length ? "Tick every string that is yours." : "A neighbor’s can answer too, so none is ticked for you. Tick the ones that are yours.";
}
