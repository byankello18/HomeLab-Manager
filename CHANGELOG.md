# Changelog

The middle number goes up for new features, the last number for fixes. A release candidate
(x.y.z-rc.n) comes before its release; versions before 1.0 (0.x) were the beta.

## 1.0.0 (2026-12-31)

- The first public release of HomeLab Manager. It's the same as 1.0.0-rc.8; the release candidates below list
  what changed on the way.

## 1.0.0-rc.8 (2026-12-27)

- Frosted Glass: the TrueNAS card on the Servers page no longer looks lighter than the other server cards (it
  had a second glass layer from when it stood on its own).

## 1.0.0-rc.7 (2026-12-27)

- No more empty strip at the right edge of short pages (from rc.6). Instead, the centred pages (Settings,
  Dashboard, Apps, Network) are centred on the whole window, so they still don't shift when one page scrolls
  and the next doesn't.

## 1.0.0-rc.6 (2026-12-27)

- Pages no longer shift sideways when one needs a scrollbar and the next doesn't (DNS to Sites, Settings to
  Servers): the scrollbar's room is kept on every page. The sign-in page is left as it was.

## 1.0.0-rc.5 (2026-12-27)

- Network: DNS and Sites are now the same width, so the DNS/Sites switch and the page under it stay put when
  you change sections (Sites was a little narrower, and everything shifted).

## 1.0.0-rc.4 (2026-12-27)

- Weekly email: the disk section is now **VM Storage Summary** and counts only each VM's own disks. Network
  shares mounted on a VM (NFS, SMB, SSHFS and the like) were counted as the VM's disk, so a VM writing to the
  NAS looked like it grew. Readings from before counted the shares, so each VM starts fresh: VMs come back
  into the section once there are two days of new readings.
- A full network share is no longer a disk alert on the VM (the NAS warns about its own space). The VM page
  still shows shares, in grey, marked Network share.

## 1.0.0-rc.3 (2026-12-26)

- Network → DNS: reserving an address is now part of the Add Record dialog. Click a free address, give it a
  name, and choose **Reserve IP Only** (kept here only) or **Reserve with DNS** (the A record, as before).
  A reserved address opens in the same dialog with Release, Save and Reserve with DNS. The hover Reserve
  button and the separate reservation dialog are gone. A name that's fine for a reservation but not for
  DNS (spaces, symbols) gets a hint with a DNS-friendly version.

## 1.0.0-rc.2 (2026-12-22)

- New logo: the house with the servers inside, everywhere in the app (top bar, sign-in, About, the browser
  tab, the phone app's icon and notifications). A simpler drawing is used where it's small. Dashboards made
  their app icons from the old logo; they're made again from the new one on the next visit. Your own logo
  (Settings → Appearance) stays.
- Network → DNS: reserve an address without a DNS record (hover a free address and click Reserve; on a phone,
  tap it and choose Just reserve it), with a name and a note. Reserved addresses count as used and leave the
  Free list. Bookkeeping only: nothing is sent to the DNS servers or UniFi. A reservation can be changed,
  released, or made into a DNS record, which takes its place.
- Updates come only from the official repository, github.com/byankello18/HomeLab-Manager: the repository and
  token settings are gone. About & Updates → Update Settings keeps "Look for new versions every 6 hours" and
  "Offer release candidates", and they save as you pick them.

## 1.0.0-rc.1 (2026-12-22)

The first release candidate for 1.0, and the first public release, under the GNU GPL v3.

- New name: HomeLab Manager. The download is homelab-manager-x.y.z.tar.gz, and new installs are called
  HomeLab Manager until you set your own name in Settings → Appearance.
- A new release signing key. Dashboards on a beta (0.x) install this one by hand once: copy the .tar.gz to
  the VM, extract it, and run sudo ./install.sh. Updates from the page work as usual after that.
- VMs show "Re-run setup" once, for the new name in the descriptions setup gives its services and tasks.
- Fresh installs: the installer suggests homelab.<your domain> as the address and wants a password of at
  least 8 characters; a Proxmox container gets 1 GB of memory. Pages with nothing set up yet no longer show
  an empty UniFi tile, an empty Plan Settings box or a DNS search bar with nothing to search.
- Backups also keep which shutdown plan stages have been tested.
- The upgrade code that only beta installs needed is gone.

## 0.82.0 (2026-12-22)

- Getting ready for 1.0. The updater now understands release candidates (1.0.0-rc.1 and so on): they're
  offered only with About & Updates → Where Updates Come From → "Offer release candidates" turned on (off
  by default). It also finds releases under 1.0's new file name (homelab-manager-x.y.z.tar.gz) as well as the
  old one, and manual upgrades take release-candidate files. Update to this before moving to 1.0.

## 0.81.0 (2026-12-22)

- Settings → Appearance → Tabs: hide the tabs you don't use (Apps, Network, Rack), for everyone who signs in.
  A hidden tab leaves the top bar, the phone's tab bar and quick search, stops checking in the background, and
  its links elsewhere ("Show in rack", the Dashboard's "Open" on Apps) go too. Nothing in it is deleted:
  turn it back on and it's all there. The Rack is now hidden until you turn it on, except where a rack has
  already been laid out, so an update doesn't take one away.

## 0.80.0 (2026-12-22)

- New sign-in page: the form sits on the right with no box around it, the dashboard's name is large in the
  bottom left, and a heartbeat line runs across behind them, fading out before the form. It keeps your own
  name and logo (Settings → Appearance), works with the Frosted Glass theme, stacks in the middle on a phone
  or narrow window, and holds still for anyone with reduced motion turned on. It's decoration only: nothing
  about your systems shows before you sign in.

## 0.79.1 (2026-12-20)

- Tailscale: a subnet route that's approved but on standby (another machine advertises the same network, and
  Tailscale routes through one at a time) no longer says it needs approval. Settings → Tailscale says it's on
  standby and names the machine carrying it, as Tailscale reports it, and whether this one is approved. The
  alert is only for a route nobody carries that isn't approved.

## 0.79.0 (2026-12-20)

- **Scrubs in the weekly email.** Under each TrueNAS pool: its last scrub's date and whether it found errors (red
  if it did), orange when there hasn't been one in five weeks or a disk is resilvering, or one that's running.
- The TrueNAS section no longer shows "read from disks" and "written to disks". Some TrueNAS versions name their
  disk graphs in a way the dashboard didn't match, so those always said 0 B. Sent and received stay (and less is
  fetched from TrueNAS).

## 0.78.0 (2026-12-20)

- The page's code is now checked by a linter before each release (tests/lint): a name nobody defines, a name
  two scripts both define, unused leftovers and the like. Its first run found four leftovers, now removed.
- The Servers tab's biggest script is split in three: cards.js (the shared card templates and graphs), vcenter.js
  and vms.js. Nothing changes on the page (every vCenter page was compared before and after).
- Every release now has to pass the checks first: GitHub runs the lint, the general regression, the page rules,
  the security test, every button on the VM pages, the Dashboard with different setups and the Proxmox tests,
  and builds nothing if one fails (tests/ci.sh, which also runs by hand). If they ever fail for a reason that
  isn't the code, a release can be run from the Actions tab with "Skip the checks".
- All graph history is now in one database (history.db): vCenter's and Proxmox's join the VMs' own readings,
  instead of JSON files rewritten every 5 minutes. The old files are read in once on upgrade, so no history is
  lost. The server uses less memory serving the graphs (about 40 MB on the test system, from about 50).
- **Proxmox backups.** Proxmox's backup jobs join Veeam's and TrueNAS's on the Dashboard's Backups card: what
  each covers, its storage and its last 14 days, from the backups really on the storage and the nodes' backup
  tasks. Proxmox VMs in no backup job are listed under it, each VM's page has a Backup line, and At a Glance
  counts them. Alerts: a failed backup (the task log names the guest and why), one overdue for how often that
  guest is usually backed up, and one a job keeps missing.
- **Proxmox node updates.** Each node's pending package updates (the list Proxmox refreshes daily) show on its
  page, with a new Proxmox VE version or kernel called out and the packages listed, and as an orange alert.
  If Proxmox won't let the token list them (older versions want Sys.Modify), the node's page says so.
- **Proxmox in the weekly email**, wherever vCenter shows up: its storage gets its own section like TrueNAS's
  pools (with how soon one fills up), node package updates and Proxmox VE upgrades under What Changed, nodes and
  guests restarted, guests added and removed, backup runs counted with Veeam's (a failure under While You Weren't
  Looking), and snapshots about to pass the age limit under Coming Up. Updates installed say "on 2 VMs and 1
  Proxmox node" rather than counting nodes as VMs.
- **Quick search.** Ctrl+K (⌘K), "/" or the new Search button finds any VM, container, server, Proxmox node,
  app, tab section (Weekly Summary, Shutdown Plan, DNS...) or Settings page by part of its name, address or URL,
  and opens it. On a phone it's an icon beside the gear and drops down from the top.

## 0.77.2 (2026-12-19)

- **The Dashboard fits whatever is set up.** Without a UPS, At a Glance takes the whole top row (alerts and
  storage no longer squeeze up beside it and stretch it); with nothing for the second column, alerts go beside
  it; with a UPS and nothing else, alerts and storage sit side by side. A lone Apps or Backups card takes the
  full width, or shares its row with a small Network & Access card, whose one or two tiles no longer stretch
  across the page. No Apps card until a link has been checked.
- With nothing set up, At a Glance says where to start (Add a VM, Connect your servers) instead of "All good".
- Proxmox on the Dashboard: nodes count in Hosts and its storage in Storage on At a Glance; the Proxmox card
  shows average CPU and memory, as vCenter's does; storage is named "local-zfs · node"; a running guest says
  which node it's on.

## 0.77.1 (2026-12-18)

- Connect OS on a Proxmox VM or container did nothing: it lost its code when the cards moved to the shared
  templates. It opens Add VM again, filled in with the guest's name and address.

## 0.77.0 (2026-12-18)

- **Proxmox cards look like vCenter's.** A node's page is laid out like an ESXi host's (CPU, memory and network
  with a 24-hour graph, storage, Settings with uptime, management address, time service, DNS against your
  defaults and SSH, hardware from a linked BMC, network cards, its VMs); a cluster's like a vSphere cluster's
  (totals and graph, a tile per node, shared storage); a VM's or container's like a vCenter VM's (figures and
  graph, Power, Snapshots and **Connect OS**, and its settings: OS, hostname, IP, size, guest agent, snapshots,
  start at boot, tags).
- **24-hour history for Proxmox**, read from Proxmox's own records every 5 minutes and kept like vCenter's. Until a
  day has passed, the older part comes from Proxmox's 30-minute averages, so it looks stepped.
- **One set of card templates.** vCenter and Proxmox now draw their host, cluster, node-tile and VM pages with the
  same code, so a layout change is made once for both. vCenter's pages are unchanged.

## 0.76.0 (2026-12-18)

- **Proxmox token setup in the app.** Settings → Integrations → Proxmox has step-by-step instructions for the
  Proxmox web page (role, user, token, and the permission for the token), plus the shell commands to copy,
  in place of a note that pointed to the README.
- **What the token can do.** Test lists each feature (seeing nodes and guests, storage, VMs' IP addresses,
  power, snapshots, rollback, shutting nodes down) as allowed or not, with the privilege each missing one
  needs. Each connection lists what its token can't do.
- A token that can't see anything (made with Privilege Separation on and given no permissions of its own)
  is now an alert, and its nodes say why, instead of empty nodes showing 0% and "All good".
- Power and Snapshots buttons, and Roll back, only show when the token may use them.
- A node whose CPU and memory Proxmox didn't send no longer shows 0%.

## 0.75.0 (2026-12-18)

- **Proxmox: other nodes.** A connection can list a cluster's other nodes (or fill them in from the cluster
  itself). When the node it uses doesn't answer, it moves on to the next one, so one node going down no
  longer loses the whole cluster: the view, power and snapshots, the shutdown plan and linked VMs keep
  working, and it goes back to the first node once that answers again.
- Settings shows each address, which is in use, and whether it answers. A backup address that stops
  answering while its node is up raises an alert.
- A power or snapshot change is never repeated through another node after a timeout (it may have got through).
- The shutdown plan no longer insists the node it connects through goes last when there are other nodes to
  move on to.

## 0.74.3 (2026-12-18)

- On Debian (a Proxmox LXC container, say), installing ipmitool brought openipmi along, whose service fails
  where the machine has no BMC of its own, so the dashboard showed "Failed: openipmi.service". ipmitool is
  now installed without it (the dashboard only uses it over the network), and an upgrade turns off an
  openipmi service that has failed. Where it runs fine, it's left alone.

## 0.74.2 (2026-12-18)

- The Proxmox LXC script runs the installer with a language every Debian container has, so apt and perl
  no longer print a page of locale warnings.
- The installer's last step names what it's installed in (VM or container), and only suggests a CNAME when
  the dashboard's web name differs from the machine's own name (a CNAME to itself can't work).

## 0.74.1 (2026-12-18)

- The Proxmox LXC script picked the ARM (arm64) Debian template on x86 nodes, so the container wouldn't
  start. It now picks the template for the node's own CPU type.
- If the container is made but setup doesn't finish (it won't start, say), the script now says so and
  gives the command to remove it and start over.

## 0.74.0 (2026-12-18)

- **Proxmox in the shutdown plan.** A stage's steps can now shut down Proxmox VMs and containers (the same
  three ways as a VM, through Proxmox, alongside the step's other VMs) and Proxmox nodes (after the step's
  ESXi hosts; Proxmox stops each node's guests first). The node the dashboard reaches a cluster through goes
  after the other nodes in its step, and the node the dashboard runs on goes last of all. The guest the
  dashboard runs in can't be added.
- The plan's checks say whether each Proxmox token may power guests and nodes off, list members no longer in
  Proxmox, and warn when the node the dashboard reaches Proxmox through comes before others.
- The plan works without vCenter: with only Proxmox or TrueNAS set up, those are what you pick from. If
  vCenter can't be read, its VMs and hosts can't be picked but the rest still can.
- Shutting nodes down needs `Sys.PowerMgmt`, now in the README's Proxmox role.
- Fixed "is in in more than one stage" in a plan error.

## 0.73.0 (2026-12-18)
- Proxmox: Power (Start, Shut Down, Reboot, Stop) and Snapshots (take, with memory if asked; roll back;
  delete) on each VM's and container's card, and on a connected machine's card when it's a Proxmox guest.
  The dashboard won't shut down, stop or roll back the guest it runs in.
- Proxmox snapshots older than the age set on the Proxmox card (7 days by default) raise an alert, as vCenter's do.
- Power and snapshot actions on Proxmox guests are listed in History.

## 0.72.0 (2026-12-18)
- New: Proxmox VE. Settings → Integrations → Proxmox connects with an API token, to a cluster (through any of
  its nodes) or to standalone nodes. The Servers tab shows each cluster with its nodes, every VM and container
  with CPU, memory, IP addresses and node, and each node's card (CPU model, versions, storage, its guests).
  A guest the dashboard also connects to over SSH shows as that machine, with a Proxmox line on its card.
- The Dashboard has a Proxmox card (each node's CPU and memory), and Proxmox storage joins the storage card and
  Health.
- Alerts: can't connect, node offline, cluster without quorum, storage full or unavailable, and a guest stopped
  that's set to start at boot.
- Settings → Servers → Check intervals has Proxmox (every minute by default).

## 0.71.0 (2026-12-18)
- New: install in a Proxmox LXC container. On the Proxmox host, `./deploy/proxmox-lxc.sh` from the release
  creates an unprivileged Debian container (ID, size, storage, network, VLAN, Tailscale and start-at-boot
  asked, all with defaults), copies the release in and runs the installer there.
- The installer works in a container too: it notices it, installs sudo and cron (Debian's container template
  has neither), and says how to pass /dev/net/tun through if Tailscale needs it.
- A machine in a container shows "LXC container" as its platform and NTP "from the host", and isn't compared
  with your default NTP servers (a container uses its host's clock).
- About shows where the dashboard runs (a VM, an LXC container or bare metal).

## 0.70.3 (2026-12-16)
- VMs that need **Re-run setup** to get something a dashboard update added now say so, with what it brings, on
  their card (for example "Re-run setup on this VM to get: no more false "Not responding" alerts") and a button
  to do it. Windows VMs set up before 0.70.2 and Linux VMs set up before scheduled self-updates are flagged.

## 0.70.2 (2026-12-16)
- Windows VMs: no more occasional "Not responding: The VM hasn't written its status yet" that a recheck cleared.
  The check could read the status file at the moment the VM was replacing it. It now tries again for a couple of
  seconds, and Re-run setup makes the VM swap the file in one step so it's never missing. If the file really
  can't be read, it says so instead of "hasn't written its status yet".

## 0.70.1 (2026-12-14)
- Plex: set it up with **Sign in with Plex** instead of copying a token. The dashboard gets its own access,
  listed under Authorized Devices in Plex, where you can remove it without changing your password.

## 0.70.0 (2026-12-14)
- New: Plex. Settings → Integrations → Plex (its address, token and the VM it runs on). Now Playing shows on
  the Dashboard tab and on that VM's card: what's playing, who's watching on which device, playing or paused,
  progress, and Direct Play, Direct Stream or Transcode, with resolution, bandwidth and Remote streams.
- The weekly summary has a Plex section: hours watched, plays, transcodes, most streams at once, who watched,
  the most watched titles, and which devices needed transcoding and why.

## 0.69.6 (2026-12-13)
- TrueNAS pools show the space you can actually use, as TrueNAS itself does (the pool's top dataset: used +
  available). The raw pool size counted RAIDZ parity disks, so RAIDZ pools looked much bigger than they are.
  Mirrors barely change. This also corrects how full a pool looks, its alerts and the weekly summary, which
  starts its pool readings over.

## 0.69.5 (2026-12-13)
- Alerts held during quiet hours wait for a fresh check when quiet hours end (at most 20 minutes), and only
  those still a problem are sent. VM results can be up to 15 minutes old, so something that fixed itself
  overnight could still go out at the end of quiet hours. Red alerts that may come through during quiet hours
  still do.

## 0.69.4 (2026-12-13)
- Clearer, shorter alerts. The title is always the thing's name and the text says what's wrong, in sentence case
  (for example "Main NAS · Pool tank is degraded", "web01 · Restart needed to finish updates",
  "UPS · On battery · 80%"). Old snapshots say how old they are. An alert that clears now reads "Resolved: …".
  The same wording shows on the Monitoring tab and in History.

## 0.69.3 (2026-12-13)
- Uses much less memory. Every HTTPS connection (TrueNAS, vCenter, BMCs, UniFi, website checks, update checks,
  alerts, mail) built its own TLS settings and loaded the whole certificate store each time, from several threads
  at once, and the process kept most of that memory. They now share one set. On the test system it settles at
  about 37 MB instead of climbing past 80 MB.
- The service limits glibc's memory pools (MALLOC_ARENA_MAX=2), so memory that's been used is given back.
- The weekly summary asks TrueNAS for its traffic history one disk or network port and one day at a time,
  not a whole week of readings in one answer.

## 0.69.2 (2026-12-12)
- Weekly Summary: the on/off switch is a big switch at the top right of the page, with On or Off beside it,
  instead of a checkbox above the settings.

## 0.69.1 (2026-12-12)
- Server cards on the Servers tab show a green strip down the left when all is well. It was the border's grey,
  so a healthy card looked like it had no status colour at all. Orange, red and grey (off) are unchanged.

## 0.69.0 (2026-12-12)
- New: a weekly summary email. Monitoring → Weekly Summary sends it (Sunday 8 AM by default): the week in
  numbers (updates installed, containers updated, backups, website uptime, power used, alerts), where disk
  space went on each VM and TrueNAS pool, how much each TrueNAS server sent, received, read and wrote, what
  broke and fixed itself, what changed, and what's coming up (certificates, disks filling, old snapshots).
  Two columns on wide screens, one on phones; light, dark or matching your mail app; follows the theme.
- New: Settings → Integrations → Email, the SMTP server it sends through, with a test button.

## 0.68.2 (2026-12-12)
- CPU is one reading everywhere: vCenter's live one for any VM on vSphere (cards, list rows, the Health page),
  the OS's own only for machines vCenter doesn't know. The small CPU figure on vCenter-only VMs now turns red at
  95%, like everywhere else. The README says where each number comes from.

## 0.68.1 (2026-12-12)
- A VM's card shows vCenter's live CPU reading, the same number as its row in the list. It showed the 24-hour
  chart's latest point, which is only recorded every few minutes, so a busy VM could look idle on its card.

## 0.68.0 (2026-12-12)
- New: Server Hardware. Settings → Integrations → Server Hardware reads each server's BMC (Supermicro IPMI, Dell
  iDRAC, HPE iLO…) over Redfish, or IPMI over LAN for older ones: temperatures, fans, power supplies, power draw
  and power state. Tie a server to its ESXi host and a Hardware section shows on that host's card; otherwise it
  gets its own entry on the Servers tab.
- Power buttons for those servers (Power on, Shut down, Reset, Power off): super admins only, each asks first, and
  each press goes in Monitoring → History.
- Monitoring: a new Server Hardware alert rule (temperatures past the BMC's limits, fans or power supplies
  failing, a BMC not answering). Settings → Servers → Check intervals: Server Hardware, every 2 minutes.
- The installer adds ipmitool (for BMCs without Redfish).

## 0.67.4 (2026-12-12)
- Frosted Glass on phones: the top bar and the tab bar are solid, so the page no longer shows through them when you scroll.
- TrueNAS card: a long disk name is cut short (the full name shows on hover) instead of running into the model, and an
  eMMC's built-in boot areas (mmcblk0boot0/1) are no longer listed as disks.

## 0.67.3 (2026-12-12)
- TrueNAS card: the same layout as the VM and host cards. An icon header, big coloured numbers (CPU, network, pool
  disk activity, how full the pools are) over one 24-hour chart, with disk activity as its amber line. Pools are tinted
  cards with the fill as a big number and the disks as tiles; backups, disks and shares get icon titles, and rows that
  need a look get an orange or red edge. Desktop and phone.
- Pop-up windows: each title has a colour icon tile for its area (VMs pink, DNS teal, Apps orange, Sites blue…).
  Questions before something that can't be undone show a red one.

## 0.67.2 (2026-12-12)
- Network tab on phones: the same refresh as desktop. The subnet tiles are tinted, a usage card shows the coloured
  numbers with their bar, used rows get a blue edge and DHCP pool rows a violet one, the sync strip has its icon, and
  sites get icon tiles coloured by state. Rows keep their height; desktop is unchanged.

## 0.67.1 (2026-12-11)
- Network tab: a visual refresh to match the rest of the app, at the same density (rows keep their height). The
  subnet card has a colour icon and a usage bar: the coloured numbers (blue used, violet in a DHCP range) are its key.
  The sync strip, subnet tabs and table follow the newer cards; used addresses get a blue edge, DHCP pool rows a
  violet one. Sites get icon tiles coloured by state (green answering, red not, grey off). Phones look as before.

## 0.67.0 (2026-12-11)
- Shutdown plan: TrueNAS servers can be shut down. Add one to any step: it gets a clean shutdown through TrueNAS's own
  API and is watched until it's off (up to 10 minutes). In a step it goes after the VMs and before the hosts.
- TrueNAS settings: an optional **Shutdown Plan** key. TrueNAS lets only a Full Admin shut down, so this is a separate
  full admin's key, used for nothing else; the read-only key still does all the reading. Test and Save check it, and
  the plan's checks and Dry run say whether each TrueNAS can be shut down.

## 0.66.0 (2026-12-11)
- New: themes. Settings → Appearance → Theme has **Default** (the look so far) and **Frosted Glass**: see-through
  panels over a soft teal, violet and pink background, from Dashboard mockup C. It applies to every tab, the
  sign-in page and pop-ups, on desktop and phone, and is saved for everyone who signs in (and in backups).
  It's a first version; tweaks can follow.

## 0.65.7 (2026-12-11)
- Upgrades: the progress bar only moves forward. The installer restarts the dashboard while it sets up the
  services; the page used to jump to the last step while it was down, then fall back when it answered again.
  Now that restart counts as the Services step, and the last step is Reloading the page.

## 0.65.6 (2026-12-11)
- Servers tab → Health Dashboard: the ring counts only what's on. Powered-off or paused VMs and hosts in
  maintenance are left out (no more "4 off or paused"), as on the Dashboard tab's Health card.

## 0.65.5 (2026-12-11)
- Upgrades: while one runs, About & Updates shows a progress bar with the percentage and the steps in plain words
  (Checking, Packages, Copying, Services, Finishing, Restarting) instead of the installer's last log line. The log
  is still there under Show Details, and opens with a plain reason if the upgrade doesn't finish.
- Server pages: disk tiles stretch to fill the row, so one or two disks no longer sit on the left.

## 0.65.4 (2026-12-11)
- Server pages: each disk (and a host's datastore) is its own small tile: its name and how full it is on top, the
  bar, then the free space, so neighbouring disks no longer run into each other. A disk that's getting full gets an
  orange or red outline.

## 0.65.3 (2026-12-11)
- Veeam: a job whose schedule the dashboard can't read yet says so on the job itself (Re-run setup on the Veeam
  server's VM once), not only above the job list.

## 0.65.2 (2026-12-11)
- Server pages: each setting has its coloured icon again, as in the mockup (network blue, system teal, vSphere violet,
  time and updates green, snapshots amber), with its label above its value, in three columns (two on smaller
  screens, one on a phone). VMs known only from vCenter match.

## 0.65.1 (2026-12-11)
- Server pages: disks (or datastores) now run across the full width, with the settings below them in two even
  columns (each label beside its value, filled top to bottom), instead of a short Disks column beside a long one.

## 0.65.0 (2026-12-11)
- Servers tab: new VM, ESXi host and cluster pages. Big CPU, memory and network numbers in their own colours
  sit over one larger 24-hour chart of all three (hover for the readings at any time). Below: disks (or
  datastores) as capsule bars beside the settings, then Packages, Scheduled Updates and Docker (or Network
  Cards and the VMs on a host) with coloured section icons, and the buttons along the bottom with icons. A
  cluster's chart is its hosts together. Works the same on a phone.
- Veeam: each job shows when it's scheduled to run (like "Every day at 10:00 PM", "Sundays at 2:00 AM" or
  "Monthly, first Saturday at 3:30 AM") next to its next run. Use Re-run setup once on the Veeam server's VM
  for it; until then the page says so and shows the next run only.

## 0.64.0 (2026-12-11)
Security review.
- Upgrades: the root service that installs them now checks the release signature itself, against the
  release key in /opt/homelabmgr, instead of trusting the dashboard's own (less privileged) account. An upload
  needs the release's .tar.gz together with its .tar.gz.sig; anything unsigned is refused unless root sets
  ALLOW_UNSIGNED_UPGRADES='y' in /etc/homelabmgr.conf.
- Super admins only: backups, restore, automatic backups, saved credentials (adding them or using them to add
  a VM), upgrades, the web address, HTTPS and Tailscale. Other accounts could download every saved password in a
  backup, send backups to their own share, or join the dashboard to an outside tailnet.
- A saved UniFi or TrueNAS API key, or UPS password, is only used for the server it was saved for. Changing
  the address (or the UPS username) needs it typed in again, so a Test can't send it somewhere else.
- The page sends security headers: a Content-Security-Policy that allows only its own scripts, nosniff,
  SAMEORIGIN framing and a same-origin referrer. The last inline click handlers are gone, and a few names from
  vCenter, the DNS tab and the Rack tab are now escaped.
- /var/lib/homelabmgr is readable only by the dashboard (750); requests with an odd Content-Length are refused.

## 0.63.0 (2026-12-10)
- Dashboard: a new Health card. It only counts what's on: powered-off VMs and hosts in maintenance are left
  out. VMs, Hosts, Storage, Apps and Backups each get a bar with one segment per thing, coloured by its
  health, and the things that need you are listed beside it (worst first; each opens on the Servers tab).
  It replaces the ring and its radar sweep.
- Apps tab: the status dots show straight away instead of a second later. The dashboard keeps the last
  check of every link ready and refreshes it in the background.

## 0.62.8 (2026-12-09)
- Fix: the Veeam configuration backup no longer alerts while it's running, or when Veeam has no result to
  report yet (as right after its service restarts). Only a Warning or Failed result alerts now. The Veeam
  page shows Running or No Result Yet for those.

## 0.62.7 (2026-12-09)
- Monitoring → Overview: open alerts are grouped by kind (Storage, Websites, Backups…), serious groups first,
  each with its counts and a header you can fold away. Every alert shows what's wrong on its own line and how
  long it's been going on, and the whole row opens it. The Serious and Need Attention tiles at the top show
  only those alerts when tapped.

## 0.62.6 (2026-12-09)
- Fix: lists you open (a VM's available updates, containers, logs) no longer close by themselves when the
  page refreshes. It happened on the phone's VM pages; Monitoring, Sites and Tailscale logs keep their state too.

## 0.62.5 (2026-12-09)
- Settings: every page now uses the same cards as Integrations and Tailscale: an icon, a title,
  a short description, a status badge where there is one (VM defaults, HTTPS, Automatic backups,
  Users, Saved credentials), an info box and the buttons at the bottom right.

## 0.62.4 (2026-12-09)

- Rack: the rack sits in the middle of the window when there's room, and shifts over only as far as
  needed to keep off-rack gear and labels on screen.

## 0.62.3 (2026-12-09)

- Rack: the drawing fills the whole page under the top bar, edge to edge, with no frame or margins, on
  a computer and on a phone. A rack shorter than the window sits in the middle of it. In Edit mode the
  editor sits along the right edge (below the rack on narrow screens).

## 0.62.2 (2026-12-09)

- Rack: network cables and their numbers no longer come and go.
  - A linked device keeps its cable when it's idle (under 1 Mb/s used to count as nothing); small
    amounts now read like 0.3 Mb/s, and an idle link shows the cable without moving strands.
  - A server keeps its switch port when UniFi drops it from its client list for being quiet (it's
    remembered for a day), and keeps the last list if UniFi is slow to answer.
  - A reading that's missing from one update keeps its last value for a minute, and the dashboard
    uses the last good vCenter results while they're being rewritten.
  - Lights on a photo stay on for an idle but linked device.

## 0.62.1 (2026-12-09)

Rack tab: a full pass for speed and polish.
- Smoother: the moving strands no longer use glow filters (redrawn on every frame); a still, soft halo
  gives the glow instead. The control bar no longer blurs what's under it. Live updates and clicks
  change only the parts of the rack that changed, so photos don't reload or flicker every few seconds.
- The editor scrolls by itself beside the rack, so the page doesn't; Undo, Redo and the save state
  (Saving… / Saved / what went wrong) sit at its top instead of in the control bar. Below about
  1100 px wide it goes under the rack.
- On a phone the rack now fills the screen down to the tab bar (the app's phone zoom left a gap).
- Device details read cleanly: traffic down and up, link speed and busy, and where the power comes
  from, each on its own line.
- Live Data lists what isn't in the rack yet first, and scrolls by itself.
- A photo the server no longer has shows the device's drawing instead of a broken picture, and an
  unused photo is now kept 30 days (was an hour), so Undo or loading a copied layout keeps its photos.
- "Numbers marked est." only shows when something is typed in.
- Moving a device up or down could swap it with off-rack gear; it can't any more.

## 0.62.0 (2026-12-09)

- Rack: pick where a device plugs in by hand: **Plugs into** lists the rack's switches, gateway and
  modem, and **Port** lists that switch's real ports from UniFi (with each one's speed and traffic), so
  the cable's traffic comes from that port. It works for shelf items too, and wins over the port UniFi
  found; pick **Found by UniFi** to go back to that.
- Rack: a cable modem (UniFi Cable Internet) shows the internet traffic. UniFi doesn't report traffic
  for the modem itself, so it shows the gateway's internet (WAN) traffic, or the modem's own when
  UniFi has it.

## 0.61.0 (2026-12-08)

- New **Rack** tab: a drawing of your rack with power and network cables, live from the UPS, vCenter,
  UniFi and TrueNAS. Edit mode builds it (equipment list, drag to place, photos of each front,
  straightened from four corners; drawers, shelves for up to three things, blanks, patch panels;
  **Powered off** for unplugged gear; undo). View mode shows just the rack, and **Open in Servers** goes
  to a device's page. A device's watts can come from a UPS outlet (**Power from**), the UPS shows its
  own load, battery and runtime, and wired servers find their switch port through UniFi. On a phone it's
  view-only, with three views you swipe between. The layout and photos are saved on the server and
  included in backups.
- **Show in rack** on the Servers tab's UPS, ESXi host and TrueNAS pages.
- UniFi: the dashboard now also reads the gateway, switches and access points (traffic, link speed,
  PoE and clients per port, read-only: `stat/device`, `stat/sta`), for the Rack tab. `GET /api/rack/live`
  gives the Rack tab's readings.
- **Network** tab: DNS and Sites are now one tab with a DNS | Sites switch, so the phone's tab bar has
  room for Rack. Old `#dns` and `#sites` addresses still open the right section.
- nginx allows the Rack tab's photo uploads (up to 1 MB) and layout saves; an upgrade rewrites the site.

## 0.60.0 (2026-12-08)

- New **Dashboard** tab, now the first tab: everything at a glance. A health ring with what needs you,
  the UPS with its 24-hour graph, open alerts and the shutdown plan, each ESXi host's CPU and memory,
  storage pools and datastores, a tile for every VM, the Apps tab's websites with their last 24 hours,
  14 days of Veeam and TrueNAS backups, and DNS, UniFi, Tailscale and HTTPS. Cards link to their pages.
  It works on a phone, and its animations stop if the device asks for reduced motion.
- The Home tab is now **Apps**. Old `#home` addresses still open it.
- Website monitoring keeps each link's last 24 hours (half-hour blocks) for the Dashboard;
  `GET /api/links/web` gives them.

## 0.59.0 (2026-12-08)

- TrueNAS: **Often off**, for a server that's off most of the time (one that wakes up for backups, say).
  It can be added while it's off; its last reading is kept and shown all the time (even after a restart),
  marked *Off: last on …*, and it raises no alerts while it's off. When it's on, it's read and alerted on
  as usual and that reading becomes the one kept.

## 0.58.0 (2026-12-08)

- **Website monitoring** for the Home tab's links: each link's page is checked every minute (Settings →
  Servers → Check intervals). One that doesn't answer, or answers with a server error, twice in a row
  shows on the Monitoring tab under the new **Websites** rule and sends alerts. Switch **Monitor** off in
  a link's settings to leave it out. The Home tab's dots use the same check.
- **Snapshots button** for VMs, next to Power: lists the VM's snapshots with **Delete**, and **Take
  Snapshot** with a name and an optional note. A slow task (a big delete) is followed to the end, with
  *Taking Snapshot* or *Deleting Snapshot* on the VM meanwhile. vCenter's account needs *Snapshot
  management → Create snapshot* and *Remove snapshot* (Settings → Integrations → vCenter).
- Under the hood: the API and the shutdown plan are split into smaller files (api_*.py, plan_*.py).
  Nothing changes in how they work.

## 0.57.5 (2026-12-08)

- A starting VM's card just says "Starting up...".

## 0.57.4 (2026-12-08)

- After **Power On**, **Reset** or **Restart**, a VM's card says *Starting* until the dashboard reaches it
  again, instead of showing the error from before it started. It's checked again and again (from 20
  seconds on, for up to about 8 minutes) until it answers, instead of once after 90 seconds.
- A VM that vCenter started after its last failed check (from here or from vCenter itself) shows as
  *Starting* too, and that old failure isn't reported on the Monitoring tab: only a check made after it
  booted counts.

## 0.57.3 (2026-12-08)

- A dashboard VM that vCenter says is off now looks like any other VM that's off in vCenter (the same
  card, with vCenter's details and graphs), keeping its own name and its Re-run setup, Recheck and
  Remove buttons.

## 0.57.2 (2026-12-08)

- A VM that vCenter says is off now shows just that on its card ("Powered off in vCenter on <host>",
  with the Power button), instead of its last readings or an SSH error. The VMs list says *Off*, it sorts
  with the other quiet ones, and its old readings (updates, disk space and so on) no longer count as
  problems on the Monitoring tab.

## 0.57.1 (2026-12-08)

- Power button: after **Shut Down** or **Restart**, the VM's card shows *Shutting Down* or *Restarting*
  until vCenter says it has happened, however long the OS takes, and then shows it at once (it used to
  look only for the first 80 seconds, so a slower shutdown still showed the VM as on).
- A VM's card shows **Powered Off** as soon as vCenter says it's off, instead of its last readings until
  the next check; after a shutdown it's rechecked right away.
- The Power dialog asks vCenter for the VM's state when it opens, so it offers the right actions (Power On
  for a VM that's off) even if the page is behind, and brings the page up to date.

## 0.57.0 (2026-12-08)

- **Power button for VMs**, through vCenter: Restart and Shut Down (the OS, through VMware Tools),
  Reset and Power Off (forced), and Power On. It's on each VM's card, also when the VM is unreachable,
  and on vCenter-only VMs. Forced actions and shutdowns ask to confirm. The dashboard's own VM and
  vCenter's VM can't be shut down from here. vCenter's account needs *Power on* and *Reset* as well as
  *Power off* (Settings → Integrations → vCenter); the button says which one is missing.

## 0.56.3 (2026-12-07)

Faster and lighter, with nothing to change on your side:

- Servers tab: no longer redrawn every 20–30 seconds while another tab is open; it's drawn when you open
  it. On the tab itself, a check that finds nothing new no longer redraws the page (which also kept
  closing tooltips and text selections).
- UPS page: the moving power line now costs almost nothing (it took about 7% of a CPU core while the page
  was open). The pulsing dot on the 24-hour chart is lighter too.
- The UPS is read for the page only while the Servers or Monitoring tab is open, and the Monitoring badge
  asks for just its count instead of the whole Monitoring page every 20 seconds.
- 24-hour graphs: a page that already has the latest numbers gets a short "unchanged" answer instead of
  the whole day again.
- Sites tab: the reachability and DNS checks run together, all sites at once, so the tab answers in about
  2 seconds at most even with many sites down.
- Checks: the NTP server names are looked up in parallel and no longer hold up other changes to the
  Servers tab's data while they wait on DNS.
- Alerts: the open-problems file is written when something changes (and every 5 minutes), not every
  30 seconds.
- The graph database is indexed by time and closed after each use; the timezone list is read once.
- nginx: compresses SVG and the app manifest too, and keeps the versioned scripts and styles until the
  next upgrade without asking again.

## 0.56.2 (2026-12-07)

- Shutdown plan: a dry run no longer fails with "not found" for vCenter (or another VM) that an earlier
  step moves to another host. In a dry run nothing really moves, so it isn't on that host yet; the
  dry run now checks the login to that host and says it would shut the VM down there once it has moved.

## 0.56.1 (2026-12-07)

- Shutdown plan: knows where VMs will be by the time their step comes. When an earlier step puts
  vCenter's host into maintenance mode, vCenter moves to another host first, and the plan now
  shuts vCenter down through that host (the stage shows it, the checks need that host's ESXi login,
  and a dry run follows the same moves). A check warns if vCenter's host goes down first and there's
  nowhere for it to move.
- Shutdown plan: VMs stopped after vCenter is off are found on the host they're on by then, not where
  they were when the stage started.
- Shutdown plan: when the dashboard's own host goes into maintenance mode, the dashboard is moved to
  another host like the other VMs, instead of the host being kept for last without maintenance mode.

## 0.56.0 (2026-12-07)

- Automatic backups (Settings → Backup): the same encrypted backup file, made every day or once a
  week at a time you pick, and copied to an SMB share such as a folder on TrueNAS. Keeps the newest
  ones you choose and deletes older ones; Test the share and Back up now buttons. A failed backup, or
  none for two periods, is an alert under Backups. smbclient is now installed with the dashboard.

## 0.55.2 (2026-12-07)

- Installing an update from GitHub no longer asks for your password: it's one click. Only a release
  newer than the one you're running, signed with the release key, installs this way. Installing from
  a file still asks for your password.
- About & Updates checks GitHub right away when it hasn't yet since the dashboard started.

## 0.55.1 (2026-12-07)

- Headers are in Title Case everywhere: page and section titles, the side and Settings menus,
  window and dialog titles, and fold-out sections (Alert Rules, Connected Devices, Shutdown Plan...).
- The first update delivered from GitHub.

## 0.55.0 (2026-12-07)

- New versions from GitHub: About & updates shows when one is out, with its notes, and installs it
  with your password. Each release is signed when it's built, and the dashboard installs it only if
  the signature checks out. Set the repository (and a token, for a private one) under
  Where updates come from. It looks every 6 hours, or click Check now; it never installs on its own.
- A dot on the version in the top bar when a new version is waiting.
- Installing from a .tar.gz is still there, under Install from a file instead.

## 0.54.0 (2026-12-07)

- The power plan is now called the shutdown plan.
- Shutdown plan: each stage shows a rough time: how far into an outage it starts and how much battery is left then, from the UPS's runtime at the current draw. On battery it counts down from now.
- Shutdown plan checks: for hosts the plan puts in maintenance mode, checks that their cluster's DRS is on and fully automated, so vCenter moves any VMs the plan couldn't move. Hosts not in a cluster are flagged too.
- Phone: the warning mark in the checks list no longer sits on its own line above the text.

## 0.53.4 (2026-12-07)

- Power plan: "Add a stage" is easier to see — a larger blue button with a short note on what a new stage does.

## 0.53.3 (2026-12-07)

- Dropdown lists (and the browser's date and time pickers and scrollbars) are dark like the rest of the app,
  instead of bright white; a VM named like vCenter no longer reads "vCenter · vCenter" in the add list

## 0.53.2 (2026-12-07)

- Power plan page redesigned so it's easier to read: each stage is a card with its number, its start
  ("Starts at 70%") and its test buttons; a stage's steps sit on a timeline, joined by "then, once
  step 1 has finished, wait …"; each VM or host is a row with an icon and colour for what happens to
  it (shut down, move, ESXi host, vCenter) and says it in words; an empty step says so. The VM
  shutdown setting is the stage's footer, and the two special VMs and the ESXi logins are one
  Plan settings panel below the stages

## 0.53.1 (2026-12-07)

- Power plan: "vCenter runs as vCenter" and "This dashboard runs as nginx" read better as "vCenter's own VM: vCenter" and
  "This dashboard's own VM: nginx" (also the two pickers' labels)
- Fix: Power plan: "+ Add a step" did nothing on a stage just added with "+ Add a stage" (until it was saved)

## 0.53.0 (2026-12-07)

- New: **scheduled updates** on each VM's page. Linux VMs: update themselves on the days and time
  you pick (all or security only, reboot if needed or not), with a timer on the VM, so it runs even
  with the dashboard off; the page shows the next run and the last result. Windows VMs: the tasks
  in your Task Scheduler folder (`\Custom\` by default, set in Settings → Servers → VM defaults),
  with their schedule, next and last run; change a daily or weekly time, turn them on or off, or
  run them now. Needs Re-run setup on each VM once
- Fix: after updating a VM (or any job on it), its card could keep showing the updates as pending:
  the job now finishes once the VM has been rechecked, so the page shows the new state right away
- Fix: the Monitoring tab's badge was slow to clear (up to a minute and a half, and not at all on
  coming back to the app until the tab was opened). Alerts look again as soon as a recheck or job
  ends, and the badge refreshes every 20 seconds and when you come back to the app
- Power plan: **steps** inside a stage. Each step starts once the one before has finished (its VMs
  off, its moves done), and after an optional wait: shut vCenter down, wait 5 minutes, then the
  hosts. Stop cuts a wait short
- Power plan: **vCenter's own VM** is found by its name or address (or picked under "vCenter's own
  VM"), and is shut down through the ESXi host it's on and watched there, so the plan knows when
  it's really off. VMs stopped after vCenter is gone go through their hosts too (they couldn't be
  stopped at all before). ESXi logins can be given for every host
- Power plan Checks: what comes after vCenter is off, step by step: moves that can't happen,
  maintenance modes that can't, and the ESXi logins that are needed

## 0.52.0 (2026-12-07)

- Power plan: each stage shows how far it's been tested, instead of "Done (by hand)": **Verified**
  once it has really run and worked (Run now, or a real outage), **Dry run passed** when a dry run
  found it makes sense but nothing was done, **Test failed** when its latest test hit a problem
  (with why on the VM or host), and **Not tested** once what it does has changed

## 0.51.0 (2026-12-07)

- Power plan Checks: vCenter's permissions are checked on the very VMs, hosts, datastores and
  resource pools the plan acts on, so a role given on a datacenter or cluster counts (it was only
  checked on vCenter's top level), and a missing one says where. Changing the vCenter settings
  checks again, the page re-checks when its results are over 10 minutes old, and Check again is a
  proper button next to when it last checked
- Power plan: moving a VM is now part of any stage, for any VM, next to shutting VMs and hosts
  down (moves go first). "Move this dashboard first" is gone: an existing one becomes the plan's
  first stage, unchanged
- Power plan: any stage can start as soon as the UPS is on battery, as well as at a battery level
- Phone: Monitoring pages always take the full width (they shrank to fit short content)
- Alerts show your logo's outline as their status-bar icon on Android, and pick up a new logo when
  it changes (they kept the old one)

## 0.50.0 (2026-12-07)

- New: **Monitoring** tab. Alerts as native notifications on your phone and browsers (Web Push),
  for everything the Servers tab watches: rules per kind of problem (off, serious only,
  everything), a wait before sending, reminders, "OK again", quiet hours, connected devices with
  a test button, and 90 days of history. Needs python3-cryptography (the upgrade installs it)
- New: **Power plan**. Shut things down in stages as the UPS battery drains, all of it yours to
  set: move the dashboard to another host first, stages with a battery level each, VMs (shut down
  / power off) and ESXi hosts (shut down, or maintenance mode first, moving their VMs off), a dry
  run, checks of what's missing, a live view during an outage with Stop, and an alert for every step
- Power plan: test one step at a time, like testing an automation's action: each stage and the
  move have **Dry run** and **Run now** (for real, whatever the battery, after a confirm)
- Power plan page is read-only until **Edit**, with Save / Cancel, so nothing changes by accident
- New: Settings → **Remote access**: install Tailscale on the dashboard's VM, connect with a login
  link or QR code, optionally as a subnet router; its login expiring is watched
- Settings → Integrations → vCenter lists the permissions the power plan needs
- The dashboard and its LAN-only sites also accept Tailscale addresses
- An alert's link opens that item on the Servers tab
- Veeam now comes entirely from Veeam's PowerShell module instead of its event log: runs, results and
  who started them from Veeam's own session history, and each VM's result per run from the job's own
  task list. A VM is always shown in the job it really ran in (two jobs running at once used to mix
  them up), and the last backup is the VM's newest restore point. It's read every 5 minutes (was 15).
  Needs Re-run setup on the Veeam VM
- New: Settings → Servers → **Check intervals**: how often the VMs, vCenter, TrueNAS and the UPS are
  read. Linux and Windows VMs are checked together (15 minutes by default, now as often as every 5)
- Phone: the Servers tab's VM list now matches the desktop's (0.49.1 only changed the desktop): each
  VM's OS and its CPU and memory bars, without the host it runs on

## 0.49.1 (2026-12-06)

- Servers: each VM in the list shows its OS (Linux or Windows) and, while it's on, small CPU and memory
  bars like the hosts have (CPU as vCenter sees it when it can). "On" is no longer written next to a
  VM that shows its bars, and the host it runs on moved off the list (it's on the VM's page)

## 0.49.0 (2026-12-06)

- Veeam: Protected VMs shows each VM's number of restore points and the space they take on disk, with
  totals in the heading. Needs Re-run setup on the Veeam VM (the page says so)
- Fix: Veeam jobs that pick VMs by tag (or folder) listed the tag itself under Protected VMs as a VM
  that hadn't been backed up yet. Only real VMs show now, and a VM with no restore points left in any
  current job (taken out of the tag, say) drops off
- Veeam: the page says when Veeam's job list hasn't come through yet (until then, old or deleted job
  names from the log can show)

## 0.48.0 (2026-12-06)

- Settings → Integrations: each integration is its own card, with an icon, a one-line description and a
  Connected / Not set up badge (TrueNAS shows how many servers)
- The "Recent jobs" list at the bottom of the page is gone. A running, finished or failed job still
  shows on its VM's page, with its log
- ESXi hosts: the network cards always show (no more expanding them)
- Veeam: the jobs shown are Veeam's current ones, read from its PowerShell module on the Veeam VM.
  Renamed jobs no longer show under their old name, and imported backups from an old install don't
  show as jobs. Each job shows its next run, a job with its schedule off says so (its VMs aren't
  counted as overdue), and a VM in a job that hasn't been backed up yet is listed. Needs Re-run setup
  on the Veeam VM
- Veeam: the optional REST API login is gone. With the job list above it only added the version,
  which now comes from the same place. A saved Veeam login is deleted

## 0.47.0 (2026-12-06)

- New: Veeam Backup & Replication on the Servers tab. Pick the Windows VM Veeam runs on in Settings →
  Integrations → Veeam and it shows under Infrastructure: each backup job with its last result, duration and recent
  runs, every protected VM with its last backup, and the configuration backup. Read from Veeam's own
  event log, so it works with the free Community Edition. A failed job or VM is serious; a warning,
  a configuration backup that didn't succeed, or a VM overdue for a backup (2 days for daily jobs,
  8 for weekly ones) is to look at. Each VM's page gets a "Backup" line
- Health: a Backups card; the ring and the five cards now sit in two rows of three
- Veeam can also read its REST API with a login (optional): the version, and the backup sets Veeam
  keeps, so a job shows before it has run and one that goes quiet for a week is flagged
- The Veeam page says when the picked VM needs Re-run setup, or has no Veeam log
- Fix: section headings in Settings → Integrations (TrueNAS, Veeam) had lost their style

## 0.46.2 (2026-12-06)

- Fix: adding a Windows VM with a saved domain login could fail to sign in. The login was saved with
  the short domain name (HOMELAB) but sent as user@HOMELAB, which Windows often can't match. Domain logins
  now use the domain's full name (user@example.home): a short name is turned into the full one when you
  save it, and logins you've already saved are updated the first time they're used
- Saved Windows logins show as user@domain everywhere
- Servers: a VM picked on the left fills the right side as one card, without a box inside the box

## 0.46.1 (2026-12-06)

A tidy-up release: nothing new to learn, the same features, cleaner insides.

- Removed the code and styles left over from the old Servers layout (folded cards, the Rows/Grid
  switch, the status chips, the sort menu, the old UPS bar, the folded vSphere and TrueNAS sections).
  The app loads less and the browser forgets the settings those used
- Servers: the Recheck button on a cluster's or host's page sits at the right edge again
- Servers: a cluster's host tiles share the width evenly instead of leaving a gap
- Servers: names in the left list keep their room; the note after them shortens instead
- Health: storage names in the Storage card are no longer cut short, and the Power card's line
  wraps instead of being cut off
- A vCenter-only VM's details line up with its name
- Phone: the filter box spans the whole width
- Fixed text that still talked about the UPS "bar" and VM "cards"
- Code: comments, the API's list of endpoints and the backup's list of contents brought up to date;
  unused code removed on the server side too

## 0.46.0 (2026-12-05)

- New: power events on the UPS page. Every time the UPS goes on battery it's logged with when, how
  long, how far the battery dropped, the peak load and (if the UPS says) why. Times the UPS couldn't
  be read for 2+ minutes are logged too. The page shows the last 30 days as a strip of days, totals
  (outages, time on battery, longest), and the list; an outage happening right now is highlighted.
  Outages are also shaded on the 24-hour chart. A year of events is kept, and they're in backups
- An outage that's still going when the app restarts carries on; one that ended while the app was
  down is closed at its last reading (shown as "about")

## 0.45.1 (2026-12-04)

- Servers tab: a VM picked on the left always shows open on the right, with no expand/collapse arrow
- Servers tab: the "‹ Health" link is gone (the Health Dashboard row on the left does that)

## 0.45.0 (2026-12-04)

- New: a "Health Dashboard" row at the top of the Servers tab's left side opens the Health summary,
  with how many things are serious or need a look
- Fix: picking something on the left (or the page refreshing) no longer jumps the left list back to
  the top
- Fix: when the UPS can't be reached, the Power card says "Offline" and when it last answered,
  instead of a long error running out of the card

## 0.44.1 (2026-12-04)

- Fix: after a reboot, nginx could fail to start (and take the whole page down) when a site on the
  Sites tab pointed at a name DNS couldn't answer yet. nginx now looks site addresses up when a
  request comes in, not when it starts
- New: the page keeps itself up. nginx keeps retrying if a start fails, the API restarts whenever it
  stops, and a watchdog checks both every 2 minutes and restarts whichever isn't answering
  (see what it did with: journalctl -t homelabmgr-watchdog)

## 0.44.0 (2026-12-03)

- New: give the UPS outlets friendly names. Click an outlet's name on the UPS page, type, and press
  Enter (Esc cancels; an empty name goes back to what the UPS calls it). Names are kept with the UPS
  settings and dropped if you point it at a different UPS
- Servers tab: picking something on the left no longer scrolls the page
- Servers tab: the left column no longer shows a scrollbar (it still scrolls with the wheel or a swipe)

## 0.43.0 (2026-12-01)

- New: a livelier UPS page. A power-flow picture runs from mains through the battery to the load, with
  dashes that move faster with more power (orange from the battery when mains is lost), a battery
  gauge with its charge and runtime, and a load ring. The 24-hour chart is bigger, with times along
  the bottom, an average line, and average / peak / low / energy figures. Outlets get a colored share
  bar and ranked rows with each outlet's watts and share; idle outlets are listed apart

## 0.42.0 (2026-11-30)

- New: the Servers tab is redesigned. On the left, an Infrastructure list (UPS, clusters with their
  hosts, standalone hosts, TrueNAS) and a VMs list, each row with a status dot and its main problem.
  The right side shows what you pick; with nothing picked it shows a Health summary: a status ring,
  Power / Compute / Storage / VMs cards, a "Needs attention" list with Update all, and "All good"
  chips. The old summary chips, UPS bar and long list of cards are folded into it
- Phone: Health first, then the two lists; each row opens its own page

## 0.41.0 (2026-11-30)

- New: TrueNAS cards show the last 24 hours from TrueNAS's own reporting: CPU, network in and out
  (interfaces with an address) and pool disk reads and writes (all pool disks added up). Read every
  10 minutes; hover a chart for its peak

## 0.40.0 (2026-11-30)

- New: TrueNAS on the Servers tab, for as many TrueNAS servers as you add (Settings → Integrations →
  TrueNAS; up to 8). Each has a card above vSphere that folds like it: pools (health, layout,
  capacity, each disk's temperature, last scrub or a running resilver), TrueNAS's alerts, snapshot,
  replication and cloud sync tasks (failures with their error), every disk, and the shares. Folded,
  it shows a slim line per pool plus disks and backups. On a phone each server is a row that opens
  its own page. Read-only, over TrueNAS's WebSocket API with an API key, every 2 minutes; Recheck
  reads it at once. In the backup

## 0.39.1 (2026-11-27)

- The folded vSphere card lists hosts in the same order as the open one (each cluster's hosts,
  then standalone hosts)

## 0.39.0 (2026-11-27)

- New: the vSphere card shows a slim line per host when it's folded: CPU and memory bars and the
  network right now (orange/red borders for host alerts, Maintenance shown). Click it to open the card

## 0.38.0 (2026-11-27)

- New: each ESXi host shows its physical network cards (under Network cards on its tile): link
  speed or down, the switch and port groups it carries, its own 24-hour line, and how much of the
  link it's using (orange when it peaked over 80%). Hover a card for its driver, MAC and peak.
  vCenter keeps per-card numbers for the past day only at statistics level 3, so the dashboard
  also reads the hosts' real-time numbers on every check and builds up the day itself

## 0.37.2 (2026-11-27)

- New: a display name for the UPS (Settings → Integrations → UPS). Empty shows the model the UPS
  reports. Changing the name or login keeps the 24-hour history

## 0.37.1 (2026-11-27)

- Fixed: connecting a UPS failed with "'<' not supported between instances of 'int' and 'str'"
  when it reports whole-UPS outlet readings (like outlet.realpower) next to per-outlet ones

## 0.37.0 (2026-11-27)

- New: a UPS bar on top of the Servers tab: power use with the last 24 hours (hover the line for
  any moment, plus the range and kWh), battery with charging, runtime and load. Orange on
  battery (with how long), red when the battery is low. Read over NUT, so it works with UniFi's
  UPSes and any other; set it up in Settings → Integrations → UPS. Hover the power for each outlet
- The UPS settings are in the backup

## 0.36.4 (2026-11-23)

- Fixed: Ping all on the DNS tab failed with "Expected 4 octets" (it read each address
  together with its short phone form, like 192.0.2.4.4)

## 0.36.3 (2026-11-23)

- Phones: vSphere opens on its own page like a server (Back returns to the list) instead of
  expanding in place. Tapping a host there goes back to the list showing that host's VMs

## 0.36.2 (2026-11-23)

- The DNS tab opens straight away. What the DC and UniFi have is kept loaded in the
  background (every minute while you use the tab, every 5 minutes otherwise), and the tab
  shows it at once instead of waiting on both servers; the DC and UniFi are also asked at the
  same time now rather than one after the other. The differences pill still checks live

## 0.36.1 (2026-11-23)

- Phones: the DNS tab's network picker is now a sheet in the app's own style (current one
  ticked, aliases and all records grouped, hidden networks folded away) instead of the
  phone's plain dropdown
- A network from UniFi now has the same Edit subnet button as the others (it was "Name it")

## 0.36.0 (2026-11-23)

- New: hide networks you don't need to see on the DNS tab (DHCP-only ones like IoT), in
  Settings → DNS (tick the ones to show) or in a network's own settings. Hidden ones stay
  one click away at the end of the list (and under Hidden in the phone's picker); their
  records stay under All records

## 0.35.3 (2026-11-23)

- Fixed: UniFi refused an alias that points to another alias ("CNAME record cannot point
  to another CNAME record"), so it stayed out of sync. On UniFi, such an alias now points
  straight to the name at the end of the chain (it resolves to the same address), and the
  DNS tab counts that as in sync. Your list and the DC keep the alias as you wrote it
- Changing or deleting an alias that others point through updates those on UniFi too
- One record UniFi refuses no longer stops the rest of a sync; the error names the record
- Aliases that would point at each other in a loop are refused

## 0.35.2 (2026-11-23)

- Fixed: DNS records in UniFi's Policy Table (Network 9.3 and later: Settings → Policy
  Engine → DNS) didn't show, so every record looked like it was missing on UniFi. The DNS
  tab now reads and writes them through UniFi's official API (DNS policies); older Network
  versions still use the old list. Test in Settings → Integrations says which one it uses
- A site name that doesn't exist on UniFi now says so, with the names it has

## 0.35.1 (2026-11-23)

- Settings → Integrations: the DC's setup commands are folded under "Setup on the DC"
- DNS on phones: the gateway tile shows the full address

## 0.35.0 (2026-11-23)

Phones only:
- Pages slide: a server's or site's page and Settings slide in from the right and back out
  when you go back (the phone's Back button too); switching tabs slides left or right
  toward the tab you picked. The top bar and tab bar stay put. Off when the phone is set
  to reduce motion
- Fixed: Settings' Back could return to the tab before Home instead of Home

## 0.34.3 (2026-11-23)

Phones only:
- The whole layout is about 12% smaller, all in proportion
- A tab you tapped earlier no longer stays lit in the tab bar

## 0.34.2 (2026-11-23)

Phones only:
- Tapping a server opens a page of its own with everything about it; ‹ Servers (or the
  phone's Back button) returns to the list
- Sites is a list of site names with a status dot; tap one for its own page with the
  details and Turn off / Edit / Delete
- DNS: the tiles at the top show the gateway, the VLAN and the full subnet mask
- Smaller text in dropdowns and fields

## 0.34.1 (2026-11-23)

Phones only:
- Everything is a little smaller: the top bar, tab bar, buttons, fields, Home icons and the
  DNS list
- Servers is now a list like the mockup: a dot, the server's name, one line of what matters
  (OS, disk, security updates…) and a badge; tap one for its full card, tap its title to
  fold it back. vSphere starts as one summary row (hosts, VMs on, full datastores); tap it
  for the full view
- Fixed on narrow screens: an opened server's title and details squeezed into a thin column

## 0.34.0 (2026-11-23)

A layout made for phones (760px wide or less; the desktop layout is unchanged):
- A slim top bar with the page's name, its main button (Edit, +) and the gear; a tab bar
  along the bottom with icons for Home, Servers, Sites and DNS
- Pop-ups slide up from the bottom as sheets, with big fields and a full-width button at
  the bottom; on/off settings are switches; fields are big enough that the phone doesn't
  zoom in when you tap one
- Settings opens as a list of its pages, like a phone's own Settings; tap one, and Back
  returns to the list. About & updates and Sign out are at the bottom
- Servers: the status chips fold into one line ("7 servers need attention", tap to show
  them, with Recheck all and Update all pending); filter and sort share one row
- DNS: one picker for the subnet (and Aliases, All records), search and history as icons,
  + as a round button, the subnet's gateway, VLAN and DHCP range as three tiles, and the
  address list as rows with short addresses (.10)

## 0.33.0 (2026-11-22)

- DNS tab: an Aliases tab next to the subnets, listing every alias (CNAME) with what it
  points to, and + Add alias
- Sites on the Sites tab get their DNS alias automatically: a site whose address is in one
  of your DNS zones gets an alias to the app's own address, copied to the DC and UniFi like
  any other record. It follows the site (changed with it, removed when the site is turned
  off or deleted), and shows a "Sites tab" badge. Sites you already have get theirs after
  the upgrade. A name that already has a record of yours is left alone
- The Sites tab says when the DNS tab added a site's alias, instead of asking you to add one
- DNS tab: subnet tabs get their own row; search and the buttons sit below them

## 0.32.1 (2026-11-22)

- Settings → Integrations: the Windows DNS server card has a Disconnect button
- Settings → DNS zones → Start over: empties the dashboard's list of records, to bring
  them in again; nothing on the DC or UniFi is changed

## 0.32.0 (2026-11-22)

- DNS tab: with nothing in the list yet, a linked server's records are offered right away
  ("Your DC has 42 records. Bring them in")
- Bringing in or copying many records now runs in the background, in batches (far fewer
  logins to the DC), with progress at the top of the tab ("Copying the list to the DC… 20
  of 69"); the tab updates by itself when it's done. Before, a big copy could outlast the
  page's request, so nothing showed until a reload
- Bringing in a server's records no longer writes them straight back to that same server
- Saving a record, and each Differences button, shows that it's working
- Settings → Integrations → Windows DNS server shows every command the DC needs, with a
  Copy button: DnsAdmins, plus access to the DNS part of WMI over SSH (without it, the
  DC answers "Cannot connect to CIM server. Access denied"); that error now says so
- The little working spinner showed as a "(" in some places

## 0.31.3 (2026-11-22)

- DNS tab: the Device column only shows when UniFi is linked

## 0.31.2 (2026-11-22)

- DNS tab: the Ping column lines up; each address keeps the same button, which shows the
  result and pings again when clicked
- The subnet's details stand out at the top in a card, like the old DNS page: subnet mask,
  default gateway, VLAN and DHCP range, then how many addresses are free, used and in a
  DHCP range

## 0.31.1 (2026-11-22)

- Fixed: Ping on the DNS tab always said "no reply". The app's service wasn't allowed to
  send pings; it now may (that's the only extra right it gets), and pings are sent by the
  app itself, so the ping command doesn't have to be installed
- Click anywhere on an address's row to change its record, or to add one for a free address
  (named after the device UniFi sees there, if any); the "+ Name" buttons are gone. Rows in
  All records open the same way

## 0.31.0 (2026-11-22)

- New **DNS** tab: your subnets with an IP map of every address (used, free, DHCP pool,
  with ping), host records (A, with PTR) and aliases (CNAME), searchable, with a history
  that can undo any change
- Link a Windows DNS server (your DC, from the Servers tab) and a UniFi gateway in
  Settings → Integrations; every change is copied to both, so they stay the same
- Differences with either one (records changed there directly) show at the top of the
  tab, with buttons to settle each one either way, or all at once
- UniFi's networks, VLANs, DHCP ranges and devices fill in the IP map
- Integrations moved to Settings → General, since it's no longer only about servers;
  backups include the DNS list and links

## 0.30.0 (2026-11-22)

- The dashboard can be installed as an app: on a phone, Install from the browser
  menu puts it on the home screen and opens it full screen; on a computer, it gets
  its own window. Its icon is made from your logo, and made again when you change it.
  The browser has to trust the dashboard's certificate (HTTPS) for Install to appear

## 0.29.2 (2026-11-22)

- Dragging a link on the Home tab shows the icon itself under the pointer, not the
  link's name and address

## 0.29.1 (2026-11-22)

- An uploaded link icon now fills the whole icon instead of sitting inside it with a
  margin (a picture that isn't square is trimmed at the edges), and is kept sharper.
  Icons uploaded in 0.29.0 keep their margin until you upload them again

## 0.29.0 (2026-11-22)

- New **Home** tab, now the first tab: your own links to everything in the homelab,
  with a built-in icon and color for each or a picture you upload
- Three layouts, picked in Settings → Home page: **Icons** (one grid, like a phone's
  home screen), **Groups** (icons in cards you name) and **Tiles** (search, pinned links
  and addresses)
- **Edit** to add, change and remove links, rename and delete groups, and drag links and
  groups into the order you want
- A green or orange dot shows whether each link answers; it and opening links in a new
  tab can be turned off
- Backups include the links and their icons

## 0.28.2 (2026-11-22)

- Certificate trust steps (Settings → Web address & HTTPS) now cover macOS and
  Linux by distro: Arch/CachyOS/Manjaro/EndeavourOS, Ubuntu/Debian/Mint/Pop!_OS,
  Fedora/RHEL/Rocky/AlmaLinux and openSUSE, with a download command that uses
  this app's address and notes on importing into Firefox and Chrome

## 0.28.1 (2026-11-22)

- Fixed: uploading a logo failed. nginx turned away anything over 16 KB sent to
  the app; logo uploads now have their own 2 MB limit (the app takes up to 1 MB)

## 0.28.0 (2026-11-22)

- **Your own name and logo:** Settings → Appearance. The name shows in the
  title bar, on the sign-in page, in About and in the browser tab; upload a
  PNG, JPEG, GIF or WebP picture (up to 1 MB) as the logo, or go back to the
  default. Both are included in backups
- New defaults: the name **HomeLab Manager** and a new logo (a house with a
  small server rack). The previous logo is no longer shipped; upload your own
  in Appearance
- The sign-in page says "Sign in to continue."

## 0.27.3 (2026-11-22)

- Settings → vCenter is now **Settings → Integrations**, with vCenter as its
  first section (room for more later)
- The whole vSphere title bar opens and closes the section, not just the
  arrow and the word "vSphere" (its Recheck button still only rechecks)

## 0.27.2 (2026-11-22)

- **Grid view redone:** every server is a tile of the same shape, so they line
  up in rows: name and its main status at the top, one line of details, CPU /
  RAM / disk bars (a dash where there's no number, e.g. disk for machines
  without the OS connected), then other badges and buttons at the bottom
- In grid view an expanded server spans the full width, so its details and
  graphs aren't squeezed
- "Password again" is now "Confirm password" (and "Confirm new password")

## 0.27.1 (2026-11-22)

- Settings → Users is just the list of accounts now: **Change password** on
  your own account and **+ Add account** (super admins) each open a popup
  instead of having their fields on the page

## 0.27.0 (2026-11-21)

- **User accounts** in Settings → Users (click your name at the top to get
  there):
  - Everyone can use the whole app and change their own password (with their
    current one; it signs them out everywhere else)
  - **Super admins** can also add and delete accounts, reset anyone's password
    and make others super admins. Your existing account is one
  - There's always at least one super admin, and no one can delete their own
    account
  - Shows when each person last signed in
- Recent jobs (and their logs) show who started them

## 0.26.3 (2026-11-21)

- A cluster's shared datastores now sit in a panel under its hosts, as wide as
  the hosts together, one line each: name, type, a full-width bar, free space
  and percent used (hosts are listed only if not every host in the cluster
  has it)

## 0.26.2 (2026-11-21)

- The Servers tab is centered and no wider than three ESXi host cards; the
  toolbar, filters, vSphere section and server list all share that width

## 0.26.1 (2026-11-21)

- The Sites tab is centered on the page, like Settings
- Example names and addresses throughout the app are generic now
  (example.home.lan, server.example.lan, 192.168.1.50:8080) instead of looking
  like real apps or your own network. The Sites address example uses your
  own domain
- The upgrade drop zone names the right file (homelab-manager-x.y.z.tar.gz)
- A site saved without some settings showed as off while nginx had it on;
  both now fill in the same defaults

## 0.26.0 (2026-11-21)

- New **Sites** tab: give a server on your network its own address, like
  example.home.lan, and nginx forwards it to that server (e.g.
  192.168.1.50:8080). Just an address and where to forward to:
  - HTTPS for every site, with a certificate from the app's own certificate
    authority (the one your PCs already trust), renewed automatically
  - Finds out on its own whether the server speaks HTTP or HTTPS (servers with
    their own self-signed certificate work too), and whether it's answering.
    Pasting a whole URL like http://192.168.1.50:8080 works
  - Only reachable from your network, websockets and big uploads work, video
    and logs stream without buffering
  - Turn a site off and on, edit or delete it. Each one shows whether its
    server is answering, and until the site's DNS record exists, exactly which
    record to add
  - Every change is checked by nginx before it's used; if nginx refuses it,
    everything stays as it was and the page shows what nginx said
  - The app's own address is listed at the top as built in
- New installs turn off nginx's welcome page (existing installs keep theirs)

## 0.25.3 (2026-11-21)

- The VMs tab is now **Servers** (its address is #servers), and its section
  in Settings is called Servers too
- Powered-off (and suspended) machines always go to the bottom of the list,
  whichever sort you pick

## 0.25.2 (2026-11-21)

- Timezone, NTP and DNS show **green** when they match your defaults, on ESXi
  host cards and VM cards alike. Orange now only means it differs (hover to
  see your default); with no default set they're shown plainly
- NTP servers given by name count as the same as your default when the name
  resolves to that address (e.g. ntp.example.lan and 192.168.1.1), on hosts and
  VMs. The names are looked up on the app's VM each time results come in
- ESXi host cards wrap long NTP and DNS lists instead of cutting them off

## 0.25.1 (2026-11-21)

- Each timezone, NTP or DNS setting that differs from your defaults now has
  its own **Remediate** button right beside it on the VM's card, which sets
  just that one
- Removed "Apply these to new VMs when I add them" (Settings) and "Apply my
  default settings" (Add VM). Adding a VM no longer changes its settings
- **Apply to VMs that differ** in Settings is unchanged

## 0.25.0 (2026-11-21)

A fresh start: the history before this version is gone, along with every bit
of code that only existed to move older installs and VMs forward.

What the app does:
- **VMs tab:** Ubuntu VMs (updates, security updates, reboot needed, health,
  timezone / NTP / DNS, Docker containers and image updates, with buttons to
  update, reboot and update containers) and read-only Windows VMs (Windows
  Update, health, time and DNS settings, domain role)
- **vCenter** (read-only): clusters, ESXi hosts, datastores, VM power, Tools,
  snapshots and alarms, matched to the VMs on the dashboard
- **24-hour graphs** of CPU, memory and network, each labeled with where it's
  seen from
- Default timezone / NTP / DNS for Linux VMs, saved credentials, encrypted
  backups, HTTPS with its own certificate authority, and upgrades from the page

Changed in this version:
- Removed: everything that handled the app's old name (the old sign-in
  cookie, old upload and backup formats, renaming an old install, and the
  Settings → VM accounts page). Backups made before 0.20 can no longer be
  restored; make a new one after upgrading
- Removed per-feature setup version checks: a VM either has the current
  setup or its card says Re-run setup (now for Linux VMs too)
- Upgrade files now contain a homelabmgr/ folder
- The page's results file moved from the web folder to
  /var/lib/homelabmgr/status.json, and the web folder is now replaced
  completely on every install. The first check after upgrading runs during
  the upgrade, so it takes a little longer than usual
- Faster and lighter: the page skips redrawing when nothing changed, a
  background browser tab stops refreshing until you look at it again, the
  results are sent as "not modified" when the page already has them, and the
  page's scripts and styles are cached until the next upgrade
- The sign-in check no longer logs an error in the browser console when
  you're signed out
- Windows status collection no longer scans services (they weren't shown)
