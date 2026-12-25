# 7. Trials that need people and devices

None of these has been done. Automated tests in desktop Chrome cannot replace them. Write results in the tables, with invented data only and without names of participants.

## A. Setting up a test address

Phones need HTTPS for offline mode. For a trial of a few hours, a [Cloudflare quick tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) gives a temporary HTTPS address to a server on your own computer. It needs no account. **This combination is not tested yet.**

1. Install `cloudflared` from [Cloudflare's download page](https://developers.cloudflare.com/tunnel/downloads/).
2. Start the application **without** `--local-demo`, so the login cookie travels only over HTTPS. On Windows:

   ```powershell
   $py = "$HOME\flood-venv\Scripts\python.exe"
   & $py -m flood_logistics --database trial.sqlite3 seed-demo
   & $py -m flood_logistics --database trial.sqlite3 serve
   ```

3. In a second window: `cloudflared tunnel --url http://127.0.0.1:8080`. It prints an address ending in `trycloudflare.com`. Use that address on the computer too.
4. Stop `cloudflared` when the trial ends.

Anyone with the address can reach the login page, and traffic passes through Cloudflare. That is acceptable only because the data is invented. The address changes each time, and a phone's saved entries belong to one address, so **keep the tunnel running for the whole trial**.

## B. Phones

Use at least one Android phone with Chrome and one iPhone with Safari. Log in while online, wait until the screen says when data was last received, and then start.

| # | Do this | It passes when |
|---|---|---|
| 1 | Turn on airplane mode. Register a request | The screen says it is saved on this device, and one entry waits |
| 2 | Still offline, close the browser completely and open the address again | The page opens and the request is still waiting |
| 3 | Still offline, restart the phone and open the address again | The same |
| 4 | Turn airplane mode off and wait one minute without touching anything | The entry is sent, and appears once on another device |
| 5 | With a departed dispatch, report a delivery offline and repeat steps 2 to 4 | The report survives and arrives once |
| 6 | Two phones open the same unverified request. Both go offline and save different amounts. Reconnect one, then the other | The second shows a conflict. A coordinator sees both amounts |
| 7 | Repeat 6 while switching airplane mode on and off several times during sending | One conflict and no repeated requests |
| 8 | Walk to where the signal is weak, or limit the phone to 2G, and save three requests | Nothing is lost or repeated, and the screen never seems frozen |
| 9 | Save a request offline, leave the phone locked for 24 hours, then reconnect | The request arrives |
| 10 | Read the screen outdoors in the sun and use it with one hand | Every button can be read and pressed |

| Date | Phone, system and browser version | Test | Result | What happened |
|---|---|---|---|---|
| | | | | |

On the iPhone, first add the address to the home screen and open it from there, before logging in. Safari deletes what a website has stored, including unsent entries, [after 7 days without anyone using the site](https://webkit.org/tracking-prevention/). WebKit says that home screen apps are exempt and keep their data apart from Safari. We have not checked this on a phone.

If an entry disappears in any test, stop. That is the failure this system must not have.

## C. A person who has never seen it

Find someone who does office or field work but did not help build this. Give them the [operator guide](guia-operador.md), a phone, and one task at a time. Say: "We are testing the system, not you. Say aloud what you are thinking." Do not help until they give up.

Tasks, in Spanish, to read aloud:

1. Entre como `demo-carga`. El Refugio Ficticio Tajy pide 20 bolsas de arroz, con urgencia alta. Lo pidieron por teléfono, planilla 15. Regístrelo.
2. Se cortó la señal (ponga el modo avión). Registre otro pedido: 10 cajas de frazadas para el Refugio Ficticio Lapacho.
3. ¿Ya llegó ese pedido al sistema? ¿Cómo lo sabe?
4. Entre como `demo-campo`. Llegó al refugio y recibieron 35 de los 40 bidones. Infórmelo.
5. Entre como `demo-autoriza`. Mire la ruta del despacho. ¿Es seguro pasar? ¿Qué haría antes de autorizar?

Before task 4, prepare a departed dispatch of 40 bidones assigned to `demo-campo`. Before task 5, plan a second dispatch.

| Task | Finished without help | Minutes | Wrong entries | Where they hesitated, in their words |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

Suggested reading of the result, which is our own choice and not a standard: tasks 1 to 4 finished without help, no wrong quantity saved, and in task 5 the person says that the system does not know whether the road is safe. If someone reads a route report as confirmed, change the screen before any demonstration. One person finds the worst problems. Three to five give a better picture.
