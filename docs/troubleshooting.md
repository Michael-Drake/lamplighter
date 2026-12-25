# Troubleshooting

The pages say what is wrong at the top, or beside the tree. This is what helps.

| What you see | What to do |
|---|---|
| **No string answered** | Usual with Docker. Type the string's address: the Twinkly app shows it in the string's device details. |
| **Nothing answered at** the address you typed | Is the string plugged in, and does the Twinkly app reach it? It has to be on the same home network as Lamplighter, not on a guest network. |
| The lights **freeze, jump** or go back to something else | Another program uses the string. Turn off Home Assistant's own Twinkly integration for it, and any timer in the Twinkly app. |
| **Its lights are not answering** | The string lost power or Wi-Fi. Lamplighter keeps trying, and goes on when it is back. |
| Your string **got another address** | Lamplighter looks for it. If it cannot search, type the new one under Settings, Trees. |
| Snow or stripes look **like a jumble** | The string has no map of its bulbs. In the Twinkly app, open the string and map it (Layout). Lamplighter picks the map up by itself. |
| The tree is **dark** | Off at this hour? The schedule says so in the Light Book. Press **Turn on**, or change the hours under Settings, The day. |
| The hours are **wrong** | Check the time zone under Settings, The day. |
| What you chose **in the Twinkly app** stays | Lamplighter leaves it until the schedule's next change. **Back to schedule** ends it now. |
| Home Assistant **refuses the token** | Its owner has to be an administrator. Make a new one and type it under Settings, Home Assistant. |
| Home Assistant **did not answer** at the address you typed | With Docker, use its address in numbers, not `localhost` or `homeassistant.local`. Home Assistant shows it under Settings, System, Network. |
| **No controls** in Home Assistant | They are helpers: Settings, Devices & services, Helpers. The file `configuration.yaml` needs its line `default_config:`, which is there unless somebody took it out. |
| The browser says the page **cannot be reached** from another device | Use the computer's address in numbers, with `:8790` after it. A firewall on that computer may have to let port 8790 in. |
| Lamplighter does not answer to **a name you gave it** | Say the name when you start it: see [Who can open it](running.md#who-can-open-it). |
| A page says Lamplighter **does not know a setting** | A settings file has something from a newer version, or a slip from editing by hand. It does nothing; everything else in the file is used, your trees play on, and the setting stays in your file. Update Lamplighter, or take the setting out. A look whose style it does not know is left out until then. |

## Look at its log

With Docker:

    docker logs --tail 50 lamplighter

In Home Assistant, open the add-on and choose Log.

## Still stuck

[Report the problem](https://github.com/duckin-alabcoat/lamplighter/issues/new/choose). A log can show addresses of your home
network, so take those out before you paste it, and never paste a token.
