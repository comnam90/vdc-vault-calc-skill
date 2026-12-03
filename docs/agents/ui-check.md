# Checking a request against the web UI

The web UI is ground truth for how the calculator is meant to be driven. Use it when a new request shape (new flags, a new topology) has only been probed through the API, or when a figure needs a UI match. The simple calculator at `https://www.veeam.com/calculators/simple/vbr` posts to the same public API (`https://calculator.veeam.com/vse/api/VmAgent`) and can be driven by any browser tool (Claude in Chrome, the built-in browser, Playwright). No sign-in is needed.

## Steps

1. **Open** `https://www.veeam.com/calculators/simple/vbr`. The VM Backup tab is selected by default. Turn on the **Advanced** toggle (top right) to see the capacity tier, archive and immutability inputs.
2. **Hook the request** before submitting. Run this in the page, since the network log doesn't show request bodies:

   ```js
   window.__cap = [];
   const of = window.fetch;
   window.fetch = async (u, o) => { const r = await of(u, o);
     window.__cap.push({url: String(u.url || u), body: o && o.body, resp: await r.clone().text()}); return r; };
   ```

3. **Set the inputs** to match the CLI run, then click **ESTIMATE** (`Ctrl+Enter`). The result opens as "Calculation Detail".
4. **Read the request and response** in the page. The body is a `Uint8Array`, so decode it there and return only what you need; dumping it raw prints one line per byte:

   ```js
   const c = window.__cap.filter(c => c.url.endsWith('/VmAgent')).pop();
   const body = JSON.parse(new TextDecoder().decode(new Uint8Array(Object.values(c.body))));
   const d = JSON.parse(c.resp).data;
   const vols = {}; for (const v of d.repoCompute.compute.volumes) vols[v.diskPurpose] = (vols[v.diskPurpose] || 0) + v.diskGB / 1024;
   ({body, totalStorageTB: d.totalStorageTB, vols, workspaceTB: d.workspaceGB / 1024})
   ```

5. **Compare** with `vcalc.py … --dry-run` (the payload) and the CLI line. The check is done when every payload field either matches or is one of the UI-only keys below, and the UI's displayed figures equal the CLI's figures.

## Hardened repository and SOBR

Advanced mode adds controls that shift the layout, so set them in this order:

1. **Reset fields**, then turn **Advanced** back on: the reset turns it off.
2. Turn **Direct to object storage?** off. It's on by default, and a block repository needs it off.
3. Set the rest from the table. Checkboxes are easiest to toggle by index from the page, e.g. `[...document.querySelectorAll('input[type=checkbox]')][n].click()`, after listing them with their state; the indices shift as sections open.

| Control | Payload field |
|---|---|
| Direct to object storage? (off) | `ObjectStorage: false` |
| ReFS/XFS? | `Blockcloning` |
| Capacity Tier? → Use Veeam Data Cloud Vault? | `isCapTierVDCV` |
| Copy policy? / Move policy? | `copyCapacityTierEnabled` / `moveCapacityTierEnabled` |
| Move period (under Move policy) | `capacityTierDays` |
| Archive tier? → Move period / Standalone archives? | `archiveTierEnabled`, `archiveTierDays` / `archiveTierStandalone` |
| Performance tier immutable? → Immutability period | `immutablePerf`, `immutablePerfDays` |
| Capacity tier immutable? → Immutability period | `immutableCap`, `immutableCapDays` (defaults to 14; vcalc's default is 30) |
| Block generation period (Advanced panel) | `blockGenerationDays` |

There's no archive immutability input. To list every text input with its value:

```js
[...document.querySelectorAll('input[type=text]')].map(i => [i.closest('fieldset,div')?.querySelector('legend,label')?.innerText, i.value])
```

## Known differences

- **UI-only keys:** the UI also sends `id`, `name`, `siteId`, `siteName` (all `"Simple"`), `instanceCount`, `isManaged` and `machineType`. None of them changes a figure.
- **Rounding:** the API returns some disk sizes a hair under the true value (39,987.19999… GB). The UI rounds half up, so a `.x5` figure can show 0.1 higher in the UI than in the CLI.
- **The UI keeps state between visits.** Click **Reset fields** before setting inputs, or check every input you rely on.
- **Leaving the page after editing fields** triggers a "leave site?" prompt, so a browser tool may not be able to close the tab. Leave it open and say so.
