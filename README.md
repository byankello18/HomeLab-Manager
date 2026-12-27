<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/homelab-manager-dark.png">
    <img src="docs/logo/homelab-manager-light.png" alt="HomeLab Manager" width="240">
  </picture>
</p>

# HomeLab Manager (homelabmgr)

<p align="center">
  <img src="docs/screenshots/dashboard-2.png" alt="The Dashboard: everything at a glance, with power, clusters, Proxmox and open alerts" width="32%">
  <img src="docs/screenshots/vm-2.png" alt="A VM's page with its OS connected: CPU, memory and network over the last day, disks, updates and settings" width="32%">
  <img src="docs/screenshots/network-2.png" alt="Network: a subnet's IP map with its DNS records, reservations and the devices UniFi sees" width="32%">
</p>

A self-hosted homelab app, served by nginx on one Ubuntu VM. It opens on the
**Dashboard**, everything at a glance. The **Servers** tab covers:

- **Ubuntu VMs:** pending apt updates (and security ones), reboot needed, health
  (CPU, memory, disks, failed services), timezone / NTP / DNS, Docker containers
  and image updates. Update, reboot and container buttons.
- **Windows Server 2019+ VMs:** read-only. Pending Windows updates, health,
  timezone / NTP / DNS, domain role. No buttons; your own scheduled tasks
  install updates.

See VERSION for the version and CHANGELOG.md for what changed. HomeLab Manager is free software under the
GNU General Public License, version 3 (see LICENSE).

## Quick Start

**You need** one of these, with network access to the machines you want to watch:
- an **Ubuntu 22.04 or later, or Debian 12 or later, VM** with **2 GB of memory**, 1 CPU and 8 GB of disk, or
- a **Proxmox VE host**, where the installer makes a Debian LXC container for it (1 GB of memory).

1. Download **homelab-manager-&lt;version&gt;.tar.gz** from this repository's **Releases** page, and copy it
   to the VM (or the Proxmox host).
2. Unpack and install:

       tar xzf homelab-manager-<version>.tar.gz
       cd homelabmgr
       sudo ./install.sh                  # on the VM
       ./deploy/proxmox-lxc.sh            # or, as root on the Proxmox host

   Every question has a suggested answer in [brackets]; Enter takes it.
3. Add a DNS record for the web address you picked, pointing at the VM (the installer shows the exact record).
4. Open the address, sign in, and follow **Get Started** on the Dashboard: add a VM, or connect vCenter,
   Proxmox, TrueNAS, a UPS and more in **Settings → Integrations**.
5. If you chose HTTPS, trust the dashboard's certificate once on each PC (see "Trusting the certificate").

Moving from another dashboard: make a backup in the old one (Settings → Backup) and restore it in the new one.

## The Dashboard

The first tab, for a quick look at everything:

- **Health:** only what's on (powered-off VMs and hosts in maintenance don't count). A bar each for
  VMs, Hosts, Storage, Apps and Backups, one segment per thing, coloured by its health, and the things
  that need you beside it (the worst first; each opens on the Servers tab).
- **Power:** the UPS's watts, battery and runtime, whether it runs from mains or battery, and its
  24-hour graph.
- **Open Alerts:** the first three from Monitoring, and whether the shutdown plan is armed.
- **Cluster:** each ESXi host's CPU and memory, its VMs and uptime.
- **Storage:** TrueNAS pools and vCenter datastores, fullest first. An often-off TrueNAS shows
  as off with when it was last on.
- **VMs:** a tile for every VM and physical machine, colored by its state.
- **Apps:** each monitored link on the Apps tab, with its last 24 hours in half-hour blocks and
  how fast it answered.
- **Backups:** Veeam jobs and TrueNAS tasks, with the last 14 days.
- **Network & Access:** DNS records, UniFi clients, Tailscale and HTTPS.

Parts you haven't set up are left out. Click a card's **Open** (or a host or VM) to go to its
page. It uses what the other tabs already read, and asks for Monitoring, the website checks, DNS
and Tailscale every 30 seconds while it's open.

## The Servers tab

On the left, a Health Dashboard row, then two lists: **Infrastructure** (the UPS, each vSphere cluster with its hosts under it,
standalone hosts, each TrueNAS, Veeam) and **VMs** (every VM, then physical machines). Each row has a
green / orange / red dot and its main problem. The right side shows whatever you pick on the left;
with nothing picked it shows **Health**: a ring of healthy / to look at / serious / off, Power,
Compute, Storage, VMs and Backups cards, a "Needs attention" list (with Update all) and the things that are
all good. Your pick is remembered in this browser; the Health Dashboard row goes back. On a phone, Health comes
first, then the two lists; tap a row to open its own page.

## Install (on an Ubuntu or Debian VM)

    tar xzf homelab-manager-<version>.tar.gz
    cd homelabmgr
    sudo ./install.sh

It asks for:
- the web address (e.g. app.example.lan)
- which network may open it (detected, e.g. 192.168.1.0/24)
- the dashboard login name and password (you sign in on the page)
- whether to show this VM itself on the dashboard
- whether new versions may be installed from the web page
- whether to use HTTPS (see below)

Answers are saved in /etc/homelabmgr.conf and reused on upgrades. To change them,
run `sudo ./install.sh --reconfigure`.

Then add a DNS record for the web address pointing at the nginx VM.

### Install in a Proxmox LXC container

On the Proxmox host, as root, from the extracted release:

    tar xzf homelab-manager-<version>.tar.gz
    cd homelabmgr
    ./deploy/proxmox-lxc.sh

It asks for the container ID, name, CPU, memory (1 GB), disk, storage, bridge, address
(DHCP or fixed), VLAN, whether to allow Tailscale inside it, and whether to start it at boot. It
creates an unprivileged container from the newest Debian template, copies the release in, and runs
the installer above inside it. Any answer can be given ahead of time as an environment variable of
the same name (`CTID=120 MEMORY=1024 ./deploy/proxmox-lxc.sh`).

In a container:
- The time comes from the Proxmox host, so the dashboard's own entry shows NTP as "from the host"
  and doesn't compare it with your default NTP servers. Set the time on the host.
- Tailscale needs /dev/net/tun. The script can pass it through; for an existing container, add to
  `/etc/pve/lxc/<id>.conf` and restart it:

      lxc.cgroup2.devices.allow: c 10:200 rwm
      lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file

- Upgrades come from About & Updates, the same as on a VM. About shows where the dashboard runs.

To move an existing dashboard into a container, make a backup in the old one, restore it in the new
one, then turn the old VM off.

## Upgrade

On the dashboard: click the version next to the name (**About & Updates**). A dot
on it means a new version is waiting on GitHub: click **Install**. No password is
needed for that: only a newer release signed with the release key installs this way. Or use **Install from a File Instead**
with the release's .tar.gz **and** its .tar.gz.sig (both are on its GitHub release page), or on the nginx
VM extract it and run `sudo ./install.sh` again. Your VMs, settings and password
are kept. Only super admins can upgrade.

The root service that installs upgrades checks the signature itself, against the release key in
/opt/homelabmgr, so nothing unsigned runs as root even if the dashboard's own account were taken over.
To install your own unsigned builds from the page, add `ALLOW_UNSIGNED_UPGRADES='y'` to /etc/homelabmgr.conf
(as root); leave it out otherwise.

### Updates from GitHub

Updates come from the official repository, github.com/byankello18/HomeLab-Manager. The dashboard
looks for a new version every 6 hours (or click **Check now**); it never installs one on its own.
**Update Settings** has two switches: **Look for new versions every 6 hours** (turn it off and the
dashboard doesn't contact GitHub at all) and **Offer release candidates**. A fork that publishes its
own releases changes `REPO` in server/releases.py along with its own server/release-key.pem.

**Offer release candidates** (off by default) also shows test versions before a release, like
1.0.0-rc.1. They're published as GitHub pre-releases; a release candidate always sorts before its
final version, so 1.0.0 replaces 1.0.0-rc.2 as an ordinary update.

Releases are built by the repository's workflow (.github/workflows/release.yml)
when VERSION changes on main and there's no release for it yet (CHANGELOG.md must
have a section for it), or when it's run by hand from the Actions tab. It signs
the .tar.gz with the Ed25519 key in the repository secret **RELEASE_SIGNING_KEY**,
and the dashboard installs a release only if that signature checks out against
server/release-key.pem, which ships with it. Someone who gets into the GitHub account but not the key can't push
an update to your dashboard.

When an upgrade changes what setup installs on the VMs, their cards say
**Re-run setup**.

## HTTPS

With HTTPS on, the dashboard keeps its own small certificate authority (CA) in
/etc/homelabmgr/tls and issues itself a certificate for its web address(es) and
IP. The certificate is renewed automatically (daily check, 30 days ahead), and
reissued when you change the address in Settings. The CA can only vouch for the
dashboard's own domain and your LAN (X.509 name constraints), so trusting it
doesn't let it impersonate other sites.

Turn HTTPS on or off in **Settings → Web address & HTTPS**, or answer the
installer question. http:// links redirect to https://.

### Trusting the certificate

Download the CA from `http://<web address>/homelabmgr-ca.crt` (or the link in
Settings). It stays reachable over plain HTTP so you can fetch it first.

- **One Windows PC:** open the file → *Install Certificate…* → *Local Machine* →
  *Place all certificates in the following store* → *Trusted Root Certification
  Authorities*.
- **Every PC in the domain:** Group Policy Management → edit a GPO linked to
  the domain → *Computer Configuration → Policies → Windows Settings → Security
  Settings → Public Key Policies → Trusted Root Certification Authorities* →
  *Import*. Then `gpupdate /force` or wait for the next refresh.
- **Linux:** copy it to /usr/local/share/ca-certificates/homelabmgr-ca.crt and run
  `sudo update-ca-certificates`.

If you change the web address to a different domain, a new CA is made and has
to be trusted again.

### Using your own certificate instead

Add these to /etc/homelabmgr.conf and run `sudo python3 /opt/homelabmgr/nginxsite.py apply`:

    HTTPS=y
    CERT_FILE='/path/to/fullchain.pem'
    KEY_FILE='/path/to/key.pem'

## Check intervals

Settings → Servers → **Check intervals**: how often the VMs (Linux and Windows alike: every 5–60
minutes, 15 by default), vCenter (5–60 minutes, 5 by default), each TrueNAS server (1–30 minutes,
2 by default), the UPS (5–60 seconds, 15 by default) and the Apps tab's websites (1–30 minutes, 1 by
default) are read. The 24-hour graphs and Veeam are
always read every 5 minutes; Recheck on any page reads it right away.

## Scheduled updates

Each VM's page on the Servers tab has a section for its update schedule.

- **Linux: Scheduled updates.** Pick the days (none = every day) and a time, all updates or
  security updates only, and whether to reboot when an update needs it. It's a systemd timer on
  the VM itself (`homelabmgr-autoupdate.timer`, running the same helper as the Update button), so
  it runs even with the dashboard off; the page shows the next run and how the last one went (its
  log is /var/log/homelabmgr-autoupdate.log on the VM). Times are the VM's own timezone.
- **Windows: Scheduled tasks.** The tasks in one folder of Task Scheduler (`\Custom\` unless you
  set another in Settings → Servers → VM defaults; Re-run setup on the Windows VMs after changing
  it), with their schedule, next and last run, and last result. **Change** sets a daily or weekly
  time, **Turn on / off** and **Run now** do just that. What a task runs and who it runs as are
  never changed, and only that folder's tasks can be touched. A task with a more complicated
  schedule (several times a day, at startup…), or one that runs as a user with a saved password,
  is changed in Task Scheduler instead.

## Adding VMs

**Add VM** on the dashboard, pick Linux or Windows, and log in once with an
account that can use sudo (Linux) or is an administrator (Windows). Saved
credentials can be picked instead of typing them; Windows credentials can
have a domain.

**Windows** needs OpenSSH Server first. Run these in an admin PowerShell on it
(also shown in Add VM, with a Copy button):

    Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
    Start-Service sshd
    Set-Service sshd -StartupType Automatic
    # then allow port 22 in Windows Firewall for every profile (the built-in rule
    # only covers Private, so domain-joined servers time out)

## TrueNAS (optional; read-only, except the shutdown plan)

Settings → Integrations → **TrueNAS**: add one or more TrueNAS servers (25.04 or later). Each gets a
row under Infrastructure on the Servers tab and its own page: pools with
capacity, layout, disk tiles with temperatures and the last scrub or a running resilver; TrueNAS's
own alerts; snapshot, replication and cloud sync tasks with failures and their error; every disk with
model, size, temperature and pool; and the SMB/NFS shares. It talks to TrueNAS's JSON-RPC API over a
secure WebSocket (wss://<host>/api/current) with an API key, every 2 minutes, and only ever reads.
Make the key from TrueNAS's user menu → My API Keys; a user with the Read-Only Administrator
privilege is enough. Add the username the key belongs to (it signs in with auth.login_ex, falling
back to the older key-only login). Leave "Check the certificate" off for TrueNAS's own self-signed one.
**Shutdown Plan** in a server's settings takes a second, optional key for the shutdown plan: TrueNAS
lets only a user with the **Full Admin** privilege shut down, so make a separate user for it (say
`shutdown`, in a group with the Full Admin privilege) and paste that user's key there. It's used only
to shut the server down; reading still uses the read-only key. Test and Save check that it logs in
and really is a full admin. Leave it empty if the main key is already a full admin's.
Orange: a disk warning, a pool over 80%, a failed backup task or a TrueNAS warning; red: a pool that
isn't healthy, a faulted disk or a critical alert.

**Often off.** For a server that's off most of the time (one that wakes up for backups, say), tick
"Often off" in its settings. It can be added while it's off. Its last good reading is kept (in
truenas-seen.json, so a restart doesn't lose it) and shown all the time, under *Off: last on 3 days
ago*; while it's off it raises no alerts and shows grey on the Servers tab. Whenever it's on, it's
read and alerted on as usual, and that reading becomes the one kept.

## Server Hardware (optional): IPMI, iDRAC and other BMCs

**Settings → Integrations → Server Hardware** reads each server's management controller (BMC): temperatures,
fans, power supplies, power draw and power state, every 2 minutes (Settings → Servers → Check intervals). It
talks **Redfish** (HTTPS) to Supermicro X10 boards with BMC firmware 3.x or later (X11 and newer too), Dell
iDRAC 7/8 with firmware 2.40 or later and iDRAC 9, HPE iLO 4/5 and most other BMCs since about 2016, and
**IPMI over LAN** (UDP 623, through ipmitool, which the installer adds) to older ones like iDRAC 6 or
Supermicro X9. "Redfish, else IPMI" tries Redfish first.

- **Show it**: tie a server to its ESXi host and a **Hardware** section appears on that host's card; otherwise
  it gets its own entry on the Servers tab (a spare server that's off most of the time, say).
- **Power buttons**: Power on, Shut down (a clean shutdown, like a short press of the power button), Reset and
  Power off. Super admins only; each asks first, the two that cut power show in red, and each press is written
  to Monitoring → History.
- **Alerts**: Monitoring's **Server Hardware** rule: a temperature past the BMC's own warning or critical
  limit, a fan or power supply failing, the BMC reporting a problem, or the BMC not answering.
- **BMC user**: reading needs the **User** role; the power buttons need **Operator** or **Administrator**.
  The password is kept in bmc.json (mode 600, in backups) and only ever goes back to the BMC it was saved for.

## Veeam Backup & Replication (optional, read-only)

Add the Windows VM Veeam runs on to the Servers tab (Add VM or Connect OS), then pick it in Settings →
Integrations → **Veeam**. It appears under Infrastructure as **Veeam**. Its page lists each backup job
with when it's scheduled (like "Weekdays at 10:00 PM" or "Monthly, first Saturday at 3:30 AM") and its next run, its last result, how long it took, who started it and its recent runs, every VM Veeam backs up with
its last backup, and Veeam's configuration backup. Each VM's page gets a "Backup" line, and Health a
Backups card. Only the VM you pick is read.

It works with the free Community Edition, whose REST API is mostly locked: everything comes from
Veeam's own PowerShell module on that VM, which Community Edition allows. Every 5 minutes the status
script (running as SYSTEM) asks it for the current jobs (schedule, next run), their runs in the last
30 days with each VM's result in each run and who started it, each VM's restore points and the space
they take, the configuration backup's last result, and Veeam's version. So a VM is always tied to the
job it really ran in (even with two jobs running at once), a renamed job shows only under its new name,
deleted jobs and imported backups from an old install don't show, a new job shows before it runs, and a
VM taken out of a job (or its tag) drops off. A job whose schedule is off doesn't count its VMs as
overdue.

Red: a job, or a VM in it, failed. Orange: a job finished with a warning or never reported a result,
the configuration backup didn't succeed, a job has gone quiet, the job list can't be read, or a VM is overdue: no backup for 2 days when its job runs
daily, 8 days when it runs weekly (worked out from the time between the job's runs).

## UPS (optional, read-only)

Settings → Integrations → **UPS**: a row under Infrastructure on the Servers tab and a page with
the UPS's power use (and a 24-hour line), load, outlets (click an outlet's name to rename it), and power events: each time it went on battery (kept for a year), battery and runtime. It reads the UPS over NUT (Network UPS Tools,
TCP 3493) every 15 seconds by default (Settings → Servers → Check intervals) and only sends LIST commands. For a UniFi UPS (UPS Tower, UPS 2U,
UPS 2U Pro), turn on its NUT server in UniFi Network; any other UPS works through a NUT server.
The UPS name is found for you; add a username and password if the NUT server asks for one.
It turns orange on battery and red when the battery is low.

## vCenter (optional)

Settings → **vCenter**: enter vCenter's address and a read-only account, then
**Test** and **Save**. To make the account in the vSphere Client:
*Administration → Single Sign On → Users and Groups* → vsphere.local → add a
user (e.g. `homelabmgr`); then *Administration → Access Control → Global
Permissions* → add it with the **Read-only** role and *Propagate to children*.

vCenter's certificate is normally signed by its own CA (VMCA). Either paste
that CA in Settings (download it from vCenter's start page, *Download trusted
root CA certificates*) or untick certificate checking.

What it shows: clusters and their hosts, ESXi hosts (CPU, memory, uptime, build, maintenance mode,
hardware sensor warnings, alarms), datastore free space, and every VM's
power, host, VMware Tools, CPU/memory, snapshots and alarms. VMs already on
the dashboard are matched by guest hostname, IP or name, get those details
on their card and an "OS" flag; the rest appear in the same list as compact
cards and can be hidden. Click a host to show only its VMs. Machines with no hypervisor that
aren't in vCenter are listed under *Physical machines*. vCenter is read every 5 minutes by default (Settings → Servers → Check intervals) and by its Recheck
button. vCenter and ESXi updates aren't tracked.

**Power button.** Every VM that vCenter knows (on its card, even when it's unreachable) has a
**Power** button: **Restart** and **Shut Down** ask the OS through VMware Tools; **Reset** and
**Power Off** are forced, like the buttons on a real machine; **Power On** starts a VM that's off.
Everything but Power On asks you to confirm first. The dashboard's own VM and vCenter's VM can't be
shut down or powered off from here, since nothing here could power them back on. The account needs
more than read-only for this: *Virtual machine → Interaction → Power on, Power off* and *Reset*
(Settings → Integrations → vCenter lists them, and the button says which one is missing).

**Snapshots button.** Next to Power: it lists the VM's snapshots, each with **Delete** (its changes
are merged into the disks, as vCenter's own Delete does), and **Take Snapshot** with a name (the date
and time to start with) and an optional note. Snapshots are taken without the VM's memory. A task
vCenter takes a while over (a big delete) is followed to the end: the VM shows *Taking Snapshot* or
*Deleting Snapshot* until it's done. The account needs *Virtual machine → Snapshot management → Create
snapshot* and *Remove snapshot*.

## Proxmox (optional)

Settings → Integrations → **Proxmox**: add a connection per cluster (to any one of its nodes, which sees the
whole cluster) or per standalone node: its address (`https://pve1.example.lan:8006`), an API token's ID and
secret, and whether to check its certificate (leave it off for Proxmox's own self-signed one). Two connections
to the same cluster are shown once.

Make the token on a Proxmox node's shell (as root). It works on Proxmox VE 8 and 9; on 8, use `VM.Monitor`
instead of `VM.GuestAgent.Audit`:

    pveum user add homelabmgr@pve
    pveum role add HomeLabManager -privs "Sys.Audit VM.Audit Datastore.Audit VM.GuestAgent.Audit VM.PowerMgmt VM.Snapshot VM.Snapshot.Rollback Sys.PowerMgmt"
    pveum acl modify / -user homelabmgr@pve -role HomeLabManager
    pveum user token add homelabmgr@pve dashboard --privsep 0

In the Proxmox web page instead: Settings → Integrations → Proxmox → *How to make the API token* has the
steps. Give the role to the **token** (Permissions → Add → API Token Permission), not only its user: a token
made with Privilege Separation on (the web page's default) gets none of its user's permissions. The dashboard
says when a token can't see anything, and lists under each connection what its token can't do.

The last line prints the secret once. `Sys.PowerMgmt` is only for shutting nodes down in the shutdown plan.
For read-only, leave out `VM.PowerMgmt VM.Snapshot VM.Snapshot.Rollback Sys.PowerMgmt`
(or use the built-in PVEAuditor role, which doesn't show VMs' IP addresses).

**Weekly email:** Proxmox shows up wherever vCenter does: its storage in its own section (like TrueNAS's
pools), node updates and Proxmox VE upgrades, restarts, guests added and removed, backup runs and failures,
and snapshots nearing the age limit.

**Updates:** each node's pending package updates, from the list Proxmox refreshes daily (its Updates page): a
count and Updates line on the node's page (with a new Proxmox VE version or kernel called out), the packages
under Packages, and an orange alert while any are pending. Proxmox doesn't mark which are security fixes. On
Proxmox VE 9 the role's `Sys.Audit` is enough to list them; older versions want `Sys.Modify`, and without it
the node's page says the token can't list them. Install them from Proxmox (Open in Proxmox).

**Backups:** Proxmox's own backup jobs (Datacenter → Backup) show on the Dashboard's Backups card with
Veeam's and TrueNAS's: what each covers, where it writes, and its last 14 days, read every 10 minutes from the
backups really on its storage (a job's days come from its schedule, so two jobs on one storage stay apart) and
from the nodes' backup tasks, whose logs say which guest failed and why. Each VM's page has a Backup line, and
guests in no job are listed. Alerts: a job that failed (naming the guest and the error), a guest whose newest
backup is overdue for how often it's usually backed up, and one a running job keeps missing. Needs only what
viewing needs (`Datastore.Audit` for the storage, `Sys.Audit` for jobs and tasks).

**Other nodes:** a connection reaches a whole cluster through one node. List the cluster's other nodes
under *Other nodes* (or click **Fill in from cluster**, which asks the cluster for their addresses), and
when that node doesn't answer it moves on to the next one, with nothing else changing: the view, power and
snapshots, the shutdown plan and linked VMs all keep working. It goes back to the first node once it
answers again. Settings shows each address and which is in use; one that stops answering while its node
is up raises an alert, so a wrong address shows up before it's needed. The same token works on every node.
A change (power, snapshot) is never repeated through another node after a timeout, as it may have got through.

What it shows (read every minute, Settings → Servers → Check intervals):
- **Infrastructure:** each cluster with its nodes under it, or a standalone node: CPU, memory, uptime,
  CPU model, Proxmox and kernel versions, local storage and the guests on it.
- **VMs:** every VM and container (templates aren't listed), with CPU, memory, node, IP addresses
  (containers from Proxmox itself; VMs from the QEMU guest agent when it runs), tags and whether it starts at
  boot. A guest the dashboard also connects to over SSH (same name or IP address) is shown as that machine,
  with a Proxmox line on its card.
- **Pages:** each node, cluster, VM and container has a page laid out like vCenter's, with a 24-hour graph
  read from Proxmox's own records every 5 minutes (kept in history.db).
- **Dashboard:** a Proxmox card with each node's CPU and memory, and its storage with the rest.
- **Power:** Start, Shut Down, Reboot and Stop on each guest's card (and on a connected machine's card when
  it's a Proxmox guest), for everyone signed in, as with vCenter. The dashboard won't shut down or stop the
  guest it runs in, or roll it back.
- **Snapshots:** take (a running VM's memory too, if asked), roll back and delete. Names use letters, digits,
  `-` and `_`. Snapshot lists are read every 15 minutes, and at once after a change.
- **Alerts:** can't connect, a node offline, a cluster without quorum, storage 80% full (90%: serious) or
  unavailable, a guest that's stopped but set to start at boot, and snapshots older than the age set on the
  Proxmox card (7 days unless changed). Power and snapshot actions are listed in History.


The **Monitoring** tab (last in the tab bar) sends alerts for the problems the Servers tab
already watches, as native notifications on phones and browsers (Web Push), even with the
dashboard closed.

- **Connected devices:** open the dashboard on each phone or browser that should get alerts
  and tap **Enable on this device** (allow notifications when asked). It needs HTTPS, and a
  phone needs the dashboard's CA installed first (see *Trusting the certificate*). After
  that, alerts arrive anywhere the device has internet; each one is encrypted for that
  device, and Chrome on Android receives it through Google's push service. The dashboard's
  VM needs to reach the internet (outbound HTTPS) to send them. **Send test** checks a device.
- **The alert's icons:** your logo (Settings → Appearance) shows on each alert, and its outline in the phone's status bar: the dashboard cuts the logo out of its background for that. The big round icon on an Android alert is the browser's; to have your logo there too, install the dashboard as an app from Samsung Internet or Chrome (Edge only adds a shortcut) and enable alerts in that app.
- **Alert rules:** for each kind of problem (VMs, backups, UPS, storage, ESXi hosts, updates,
  settings, remote access, the shutdown plan): **Off**, **Serious only** (red) or **Everything**
  (orange too). A wait before sending skips blips, open problems are repeated every N hours,
  and a "Resolved:" alert says when one clears. Quiet hours hold alerts overnight (red ones can
  still come through) and send what was held together in the morning, after a fresh check (at most 20 minutes later), leaving out anything that fixed itself. UPS and shutdown plan
  alerts never wait and are never held.
- **Overview** shows what's open and what each problem's alert status is; **History** keeps
  every alert for 90 days. Problems that were already open when alerts were first turned on
  don't send right away; they come back as reminders.

The server checks every 30 seconds; VM results come from the 15-minute checks.

## Weekly summary email

**Monitoring → Weekly Summary** sends one email a week (Sunday 8 AM by default) that says what the
dashboard can't show at a glance: what happened while you weren't looking.

- **The Week in Numbers:** updates installed, containers updated, backups, website uptime, power used by
  the rack (from the UPS), alerts and how many cleared on their own.
- **VM Storage Summary:** how much each VM's own disks grew or shrank (network shares mounted on a VM, such as
  NFS or SMB from a NAS, aren't counted: the NAS's growth shows under its storage). **TrueNAS Storage:** each pool's change
  and how full it is, its last scrub (and any errors it found, or a resilver), plus how much each server sent and received over the network that week (from TrueNAS's
  own reporting; a server that was off shows no traffic).
- **Plex** (if it's set up): hours watched, plays, how many were transcoded, the most streams at once,
  who watched, the most watched titles, and which devices needed transcoding and why.
- **While You Weren't Looking:** outages, restarts and alerts that came and went. **What Changed:**
  updates, new or removed VMs, container updates, dashboard upgrades. **Coming Up:** certificates
  expiring and disks filling within 30 days, old snapshots.
- A section with nothing to say is left out. The dashboard keeps a week's readings to do this (in
  weekly.json); the first email after installing just has less in it, and changes need two days of readings.
- **Look:** wide screens get two columns, phones get one. **Light/dark:** Match my mail app (default),
  Always light or Always dark. It follows the dashboard's theme (Default or Frosted Glass) and logo.
- **Preview** shows the email with this week's data; **Send now** sends it right away.

### Email (SMTP)

Settings → Integrations → **Email** holds the mail server it sends through: server, security (STARTTLS,
SSL/TLS or none), port, login, From and one or more To addresses. Most providers want an app password
rather than your normal one. **Send test** checks it. The password is never shown again; changing the
server or port asks for it again. Only super admins can change it or send. If a weekly email fails, it
shows on the Weekly Summary page and as a settings alert.

## Plex

Settings → Integrations → **Plex**: the Plex server's address (like `http://192.168.1.20:32400`) and the VM it
runs on, then **Sign in with Plex**. A Plex page opens; approve it with the account that owns the server. The
dashboard gets its own access (a token only it has, never sent to the page), listed under **Authorized
Devices** in Plex with the dashboard's name, where you can remove it at any time. Removing Plex here forgets
the sign-in; remove it under Authorized Devices too to revoke it completely. Signing in goes through plex.tv
once; after that the dashboard only talks to your Plex server. Only super admins can change it.

**Now Playing** shows on the Dashboard tab and on the linked VM's card on the Servers tab: each stream's
poster, title (show, season and episode for TV), who's watching on which device, playing or paused, how far
in and the time left, and whether it's Direct Play, Direct Stream (repackaged, picture untouched) or
Transcode (with HW when hardware does it), with resolution, bandwidth, and Remote for streams from outside
your network. It refreshes every 10 seconds while it's on screen.

The dashboard asks Plex (its own API, on your network) every 30 seconds and records each play: who, what,
on which device, how long it actually played (paused time doesn't count; under a minute isn't a play) and
whether it was ever transcoded. That's what the weekly summary's Plex section uses. Plays are kept 60 days.

## The shutdown plan

Monitoring → **Shutdown plan** shuts things down in stages as the UPS battery drains. Nothing is
built in: you decide every step, and it does nothing until you **arm** it.

- **Stages**, in order, each starting **on battery** (as soon as the UPS is on battery) or **at** a
  battery level. A stage can have **steps**: step 2 starts once step 1 has finished (its VMs are
  off, its moves done), and after a wait you set, if any. Say, shut vCenter down, wait 5 minutes,
  then shut the hosts down. The members:
  - **Move a VM** to another host (and datastore, if you pick one). Any VM can be moved, this
    dashboard's own included: move it to a host that outlasts the rest (a laptop host on its own
    battery, say).
  - **Shut down a VM:** shut down, then power off if still running after a wait; shut down only
    (never force); or power off at once. The dashboard's own VM is never shut down by the plan.
    **vCenter's own VM** (found by its name or address, or picked under *vCenter's own VM*) is shut
    down through the ESXi host it's on and watched there, after the other VMs in its step; any VM
    stopped once vCenter is gone goes through its host the same way. That needs the host's ESXi
    login (the plan's *ESXi logins* list every host).
  - **ESXi hosts:** shut down (anything still running is stopped by ESXi); or **maintenance mode
    first**: its running VMs are moved to other hosts (the ones that can't move are shut down),
    then once it's in maintenance mode it shuts down. If it doesn't get there in time, it's shut
    down anyway or left running, as you choose.
  - **TrueNAS servers** (physical ones; a TrueNAS VM is just a VM): a clean shutdown through
    TrueNAS's own API (system.shutdown, the same as its Power → Shut Down), then watched until it
    stops answering (up to 10 minutes, or the stage's wait if longer). Needs a full admin's key (see
    TrueNAS above). Put it in a step after everything stored on it is off: VMs on its iSCSI or NFS,
    and the hosts using it.
  - **Proxmox VMs and containers:** shut down through Proxmox, the same three ways as a VM, at the
    same time as the step's other VMs. The guest the dashboard runs in can't be added.
  - **Proxmox nodes:** shut down through Proxmox (it stops the node's guests first, in their
    shutdown order), after the step's ESXi hosts. The node the dashboard reaches a cluster through
    goes after the step's other nodes, and the node the dashboard runs on goes last of all. Needs
    `Sys.PowerMgmt` (see Proxmox above); the plan's checks say if the token lacks it.
  The plan works without vCenter: with only Proxmox (or TrueNAS) set up, those are what you pick from.
- When the UPS goes on battery the plan starts; each stage runs, in order, as soon as it's due. In
  each step, VMs are moved first, then VMs (and Proxmox guests) are shut down, then TrueNAS servers, then hosts, then Proxmox nodes. **Stop the plan** also cuts a
  wait between steps short. If the UPS reports a low battery, every stage left runs at once. If power comes back
  first, the stages that haven't started don't run, and nothing is turned back on. **Stop the
  plan** does the same by hand. A host the dashboard runs on goes down last, after its final alert.
- **Dry run** walks the whole plan without changing anything and shows what each step would do.
- Each stage also has its own **Dry run** and **Run now**, to test one step at a time. Run now does it for real, whatever the battery, after you confirm; it uses the saved plan, sends the same alerts, and shows up in History as a run by hand. Each stage shows how far it's been tested: **Verified** once it has really run and worked (Run now, or a real outage); **Dry run passed** when a dry run found it makes sense, though nothing was done; **Test failed** when its latest test hit a problem, with why on the VM or host that failed. Changing what a stage does (not its name) puts it back to **Not tested**.
- The page is read-only until you click **Edit**; then **Save** or **Cancel**. Dry run and Run now are there when you're not editing, and always use the saved plan.
  **Checks** shows what's missing: vCenter permissions, ESXi logins, room where each VM moves to,
  VMs in no stage, stages that come after vCenter or the dashboard's own host is off.
- vCenter needs more than read-only for this; the permissions are listed in Settings →
  Integrations → vCenter. Hosts are shut down through vCenter, or directly with the ESXi
  login you give for each host once vCenter itself is off.

## Remote access (Tailscale)

Settings → **Remote access → Tailscale** installs Tailscale on the dashboard's VM (from
Tailscale's own package source; needs changes from the web page allowed) and lets the dashboard
run it. **Connect** shows a login link and a QR code to sign in with. Optionally it becomes a
**subnet router** for this VM's network (approve the route once in the Tailscale admin console;
two subnet routers for the same network back each other up). The VM's own DNS isn't changed.
It shows the machine's tailnet name and addresses and when its login expires (turn off key
expiry for this machine in the admin console), and alerts if it's logged out, disconnected or
about to expire. The dashboard and its sites accept Tailscale addresses as well as your LAN.

## Apps page

The **Apps** tab holds your own links to everything in
the homelab. Click **Edit** to add, change, remove and drag links around. Each
link gets one of the built-in icons in a color you pick, or a picture you upload
(any image the browser can open, SVG included; it fills the icon's square,
and a picture that isn't square is trimmed at the edges). **Settings → Apps Page** picks the layout:

- **Icons**: one grid, like a phone's home screen
- **Groups**: the same icons sorted into cards you name (links without a group go under Other)
- **Tiles**: a search box, pinned links on top, and every link with its address

A small green or orange dot shows whether each link answers; that and opening
links in a new tab can be turned off there too.

**Website monitoring.** Each link's page is asked for every minute (Settings → Servers → Check
intervals), with or without the page open. It's down when it doesn't answer, or answers with a
server error (5xx), twice in a row; a login page, a redirect or any other answer counts as up, and
certificates aren't checked. The Dashboard shows the last 24 hours of each. A down link shows on the Monitoring tab under **Websites** and sends
alerts by the rules there. Switch **Monitor** off in a link's settings to leave it out (its dot then
comes from a quick connection to its address and port). Results are kept in webmon.json.

Links are kept in /var/lib/homelabmgr/links.json and uploaded icons in link-icons/,
and both are included in backups.

## The Rack tab

A drawing of your rack, with its cables: power from the UPS to each device and network from the
gateway and switches down to each server and access point, each labelled with its watts and its
traffic down and up (in Mb/s or Gb/s). Busy links turn orange, links near their limit red.

- **Edit** builds the rack: pick its size, add equipment from the list (UniFi gear, servers, 1–4U
  drawers, shelves holding up to three things, patch panels, blanks, a UPS), drag it into place, and
  give it a photo of its front. Photos are straightened from four corners you drag; access points can
  be cropped square or round. **Powered off** marks gear that's in the rack but unplugged.
  **View** shows just the rack; tap a device to see its readings, or **Open in Servers** for its page.
- **Live Data** links rack devices to what the dashboard already reads: the UPS (battery, runtime and
  its own measured load), ESXi hosts from vCenter (state, alarms, CPU and memory), UniFi's gateway,
  switches and access points (traffic, link speeds, PoE, clients) and TrueNAS. A wired server finds its
  switch port through UniFi, from its management address; or pick **Plugs into** and **Port** yourself
  (the port list comes from UniFi, and the cable's traffic comes from that port). **Power from** takes a device's watts from one
  of the UPS's outlets (UniFi's UPSes measure each). Numbers you type are marked *est.*
- **Show in rack** on the Servers tab's UPS, host and TrueNAS pages opens the rack with that device picked.
- On a phone the rack is view-only, and you swipe between three views: the numbers on the left with
  the rack close up, the whole rack, and the angled view with numbers on both sides.

The layout is saved on the server (rack.json) and shared by everyone who signs in; photos are kept
in rack-photos/. UniFi readings use the API key from **Settings → Integrations → UniFi** and are
read only while the Rack tab is open. The rack page itself is web/rack.html, shown in a frame.

## Network: DNS

The **Network** tab has two sections, **DNS** and **Sites**, with a switch at the top. Old `#dns`
and `#sites` addresses still open them.

The **DNS** section keeps your subnets, which address is what, host records (A)
and aliases (CNAME) for your own zones (set in **Settings → DNS zones**). Each
subnet has an IP map: every address, used or free, with its names, the device
UniFi sees there and a ping button. History keeps every change and can undo it.

Click a free address to name it. The dialog's **Name** works two ways: **Reserve with DNS** adds the host
record (copied to the linked DNS servers), and **Reserve IP Only** just holds the address (a printer, a
spare for later) with no DNS record. A reserved address counts as used and leaves the Free list.
Reservations are kept here only: they aren't sent to your DNS servers or to UniFi, so they don't stop a
device from taking the address. Click one to change it, **Release** it, or **Reserve with DNS** (the record
takes its place). A reservation's name can be anything; a DNS name needs letters, numbers and dashes.

Link DNS servers in **Settings → Integrations** and every change is copied to them:

- **Windows DNS server (domain controller)**: pick it from the Servers tab (it
  needs the dashboard's Windows setup), and on it run once, as an administrator,
  the commands shown there: they add homelabmgr to DnsAdmins and to Distributed COM
  Users, and let DnsAdmins use the DNS part of WMI (root/Microsoft/Windows/DNS)
  over a remote login like SSH. Changes are made
  over SSH with the DnsServer PowerShell commands; host records get their PTR
  record too when the reverse zone exists.
- **UniFi** (a UniFi OS gateway): paste an API key made on the console under
  Settings → Control Plane → Integrations. Changes go to the gateway's DNS
  records (the Policy Table's DNS entries on Network 9.3 and later), and its networks, DHCP ranges and devices fill in the IP map.

Sites on the Sites tab whose address is in one of your zones get an alias (CNAME)
to the app's own address automatically, so they lead to this VM; the alias follows
the site and goes when it's turned off or deleted.

The dashboard's list is what both follow. A record changed straight on the DC
or in UniFi shows as a difference (the strip at the top of the tab), with a
button to settle each one either way, or all at once. When you first link a
server, its records show up there: "Add all to the list" brings them in.
Records Windows makes for Active Directory itself (names starting with `_`,
DomainDnsZones, ForestDnsZones) and ones computers register themselves are
left alone; the IP map still shows the latter. The list is kept in
/var/lib/homelabmgr/dns.json, the links (with the API key) in
dns-integrations.json (mode 600), both included in backups.

## Network: Sites (reverse proxies)

The **Sites** section gives a server on your network its own address: enter the
address (e.g. `example.home.lan`; it has to be in the app's own domain) and
where to forward to (e.g. `192.168.1.50` port `8080`). nginx then answers for
that name and passes everything on. Every site gets HTTPS from the app's
certificate authority, renewed automatically, so PCs that trust the app trust
its sites too. Sites are LAN-only unless you untick that under More options.

Then add a DNS record for the name pointing at this VM (a CNAME to the app's
own address is simplest); the tab shows which record until it exists.

Changes are made by the same root service as web upgrades, so they need
"Allow installing new versions from the web page" turned on in the installer.
Each change is tested by nginx first and undone if nginx refuses it. The sites
live in /var/lib/homelabmgr/sites.json; the nginx side is written to
/etc/nginx/sites-available/homelabmgr-sites (don't edit it by hand) and their
certificates to /etc/homelabmgr/tls/sites/.

Some apps need to be told they're behind a proxy. Home Assistant, for example,
answers 400 until its configuration.yaml has:

    http:
      use_x_forwarded_for: true
      trusted_proxies:
        - <this VM's IP>

## 24-hour graphs

CPU, memory and network for the last day, on each VM's, ESXi host's and cluster's
page: the big numbers at the top (CPU teal, memory violet, network blue) are the key for one chart
of all three (hover it for the readings at that time); a cluster's chart averages its hosts' CPU and
memory and adds up their network. Host tiles in a cluster keep their own small charts. CPU and network for anything on vSphere come from vCenter's own
5-minute history; memory comes from the OS when the dashboard is connected
to it (ESXi can't see inside a guest's memory); physical machines are
sampled every 5 minutes by the dashboard. The dashboard's samples are kept
3 days in /var/lib/homelabmgr/history.db.

**CPU now** (a VM's big number and its bar in the list) is the same reading everywhere: vCenter's live one,
refreshed every few seconds and the one vCenter's own alarms go by, for any VM on vSphere that's on; the
OS's own reading only for machines vCenter doesn't know (physical ones). vCenter measures against the CPU's
base speed, so a VM whose processor is boosting can show more than the OS does, even over 100%.

## Installing it as an app

Over HTTPS, with the certificate trusted, browsers offer to install the dashboard:
**Install** in the menu on Android (Chrome or Edge), the install button in the
address bar on a computer. It then has its own icon and opens without the
browser's address bar. The icon is made from your logo (Settings → Appearance)
the next time the page is opened after the logo changes; an app installed before
a change picks up the new icon when the browser next updates it.

## Theme, name and logo

**Settings → Appearance → Theme** picks how the whole dashboard looks, for everyone who signs in:
**Default** (solid dark panels) or **Frosted Glass** (see-through panels over a soft background of
colour). It changes as you pick it; other open browsers change the next time they load the page.

**Settings → Appearance → Tabs** hides the tabs you don't use: **Apps**, **Network** and **Rack**
(Dashboard, Servers and Monitoring always show). A hidden tab is off the top bar and the phone's tab bar,
out of quick search, and not checked in the background; its "Show in rack" or "Open" links go too. Nothing
in it is deleted: turn it back on and everything's where you left it. The Rack is hidden until you turn it
on, except on a dashboard that already has a rack laid out.

**Settings → Appearance** also sets the name shown in the title bar, on the sign-in
page and in the browser tab (default: HomeLab Manager), and the logo: upload
a PNG, JPEG, GIF or WebP picture up to 1 MB, or use the default. They're kept in
/var/lib/homelabmgr/brand.json (with the theme) and brand-logo, and included in backups.

## Accounts

**Settings → Users** (or click your name at the top). Every account can see
everything and work on the VMs. The account made by the installer is a **super admin**: super admins
can also add and delete accounts, reset anyone's password and make others super
admins, and they alone can use what hands out every secret or changes the dashboard's own VM:
saved credentials (adding them, or using them to add a VM), backups and restore, automatic backups,
upgrades, the web address, HTTPS and remote access (Tailscale). Everyone else can only change their own password. There's always at
least one super admin, and you can't delete your own account. Changing or
resetting a password signs that person out everywhere else. Job logs show
who started them.

## Backup and restore

**Settings → Backup** downloads one file, encrypted with a passphrase you
choose, holding the VM list, default settings, saved credentials, the vCenter
connection, the Sites tab's sites, the DNS tab's list and links, your Apps links and icons, your name and logo and the dashboard's SSH key. To rebuild the dashboard: install on the new VM, then
**Settings → Restore from a backup**. The VMs don't need setup again (if the
new VM has a different address, VMs that limit SSH by address may need
updating). Accounts and their passwords aren't in the backup.

The file can also be opened by hand:

    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in homelabmgr-backup-<date>.bin

### Automatic backups

**Settings → Backup → Automatic Backups** makes the same file on a schedule (every
day, or one day a week, at a time you pick) and copies it to an SMB share, like a
dataset shared from TrueNAS: enter the share and folder (`//nas.example.lan/backups/homelab`),
an account that can write there, and a passphrase. Missing folders are made. Only
the newest backups you choose to keep stay on the share; older ones are deleted
(only files named `homelabmgr-backup-*.bin`). **Test the share** writes a small
file and deletes it again. A failed backup, or none in two periods, shows under
Monitoring (Backups).

It uses smbclient, which install.sh installs. The share's password and the
passphrase are saved in /var/lib/homelabmgr/autobackup.json (mode 600) so backups
can run on their own; keep your own copy of the passphrase, since you need it to
restore.

## Uninstall

    sudo ./uninstall.sh           # keeps /var/lib/homelabmgr, so reinstalling picks up where you left off
    sudo ./uninstall.sh --purge   # deletes everything, including the SSH key and the HTTPS CA

## What lives where

On the nginx VM:

| Path | What |
|---|---|
| /opt/homelabmgr/ | API, collector, nginx/HTTPS helper, agent scripts |
| /var/www/homelabmgr/ | the page and homelabmgr-ca.crt (replaced on every install) |
| /var/lib/homelabmgr/hosts.json | your VM list |
| /var/lib/homelabmgr/status.json | the latest results the page shows |
| /var/lib/homelabmgr/sites.json | Network → Sites' sites |
| /var/lib/homelabmgr/rack.json, rack-photos/ | the Rack tab's layout and its photos |
| /var/lib/homelabmgr/links.json, link-icons/ | the Apps tab's links and uploaded icons |
| /var/lib/homelabmgr/dns.json, dns-integrations.json, dns-history.jsonl | Network → DNS's list, its DC/UniFi links, its history |
| /var/lib/homelabmgr/settings.json | default timezone / NTP / DNS |
| /var/lib/homelabmgr/mail.json | Email settings and the weekly schedule (mode 600) |
| /var/lib/homelabmgr/plex.json | the Plex server, its token and its VM (mode 600) |
| /var/lib/homelabmgr/proxmox.json | Proxmox connections and their API token secrets (mode 600) |
| /var/lib/homelabmgr/plex-plays.json | 60 days of Plex plays, for the weekly summary |
| /var/lib/homelabmgr/weekly.json | the week of readings the weekly summary uses |
| /var/lib/homelabmgr/credentials.json | saved logins (mode 600) |
| /var/lib/homelabmgr/vcenter.json | vCenter address, read-only login, hidden VMs (mode 600) |
| /var/lib/homelabmgr/users.json | accounts (passwords as salted hashes) |
| /var/lib/homelabmgr/jobs/ | job logs |
| /home/homelabmgr/.ssh/homelabmgr_ed25519 | the dashboard's SSH key |
| /etc/homelabmgr.conf | installer answers, web address, HTTPS |
| /etc/homelabmgr/tls/ | the HTTPS CA, the app's certificate and each site's (root only) |
| /etc/nginx/sites-available/homelabmgr-sites | the Sites tab's nginx config (written by the app) |
| /etc/cron.d/homelabmgr | every 5 min: a full check when it's due (Check intervals), graph samples, vCenter when due, Veeam; certificate renewal |
| /var/lib/homelabmgr/history.db | the dashboard's own graph samples (3 days) |
| /var/lib/homelabmgr/alerts.json, alerts-state.json, alerts-history.json | alert rules, open problems, alerts sent |
| /var/lib/homelabmgr/push.json | the app's Web Push key and connected devices (mode 600) |
| /var/lib/homelabmgr/powerplan.json, powerplan-run.json, powerplan-dry.json, powerplan-runs.json | the shutdown plan (ESXi logins, mode 600) and its runs |
| /var/lib/homelabmgr/tailscale.json | Remote access settings |
| /var/lib/homelabmgr/schedule.json | Check intervals |
| /var/lib/homelabmgr/autobackup.json, autobackup-state.json | automatic backups: the share, its login and the passphrase (mode 600); the last run |
| /var/lib/homelabmgr/releases.json | where new versions come from (GitHub repository and token, mode 600) |
| homelabmgr-api.service | the API (127.0.0.1:8088, behind nginx at /api/) |
| homelabmgr-selfupgrade.path/.service | runs upgrades and address/HTTPS changes as root |

The app runs as the `homelabmgr` user, and logs in to each VM with an account
of the same name that setup creates there.

On each **Ubuntu** VM (including this one if it's on its own dashboard):

- user `homelabmgr`: SSH key login only, password locked
- /usr/local/sbin/homelabmgr-upgrade, homelabmgr-docker, homelabmgr-config
- /etc/sudoers.d/homelabmgr: lets homelabmgr run only those, with fixed arguments
- if you apply default settings: 50-homelabmgr.conf / homelabmgr.sources /
  50-homelabmgr-dns.conf drop-ins for time sync and DNS

To remove: `sudo systemctl disable --now homelabmgr-autoupdate.timer; sudo rm -f /etc/systemd/system/homelabmgr-autoupdate.* /etc/homelabmgr/autoupdate.conf; sudo userdel -r homelabmgr; sudo rm /etc/sudoers.d/homelabmgr /usr/local/sbin/homelabmgr-*`
(on this VM, uninstall.sh instead)

On each **Windows** VM:

- user `homelabmgr` (a domain user on a domain controller): standard user, key login only
- C:\ProgramData\ssh\homelabmgr_authorized_keys and a `Match User homelabmgr` block at
  the end of C:\ProgramData\ssh\sshd_config (plus `homelabmgr-ssh` in AllowGroups
  if you use AllowGroups)
- scheduled tasks `homelabmgr-update-check` (Windows Update, every 4 h),
  `homelabmgr-status` (status, every 5 min) and `homelabmgr-tasks` (applies a change to a task in
  your tasks folder, on demand), all as SYSTEM; homelabmgr may only start `homelabmgr-status` and
  `homelabmgr-tasks`, and leave requests in C:\ProgramData\homelabmgr\requests
- C:\ProgramData\homelabmgr\ (the task scripts and their results)

Removing a Windows VM on the dashboard shows the PowerShell to clean it up.

## Troubleshooting

Forgot your password? A super admin can reset it in **Settings → Users**. If
it's the super admin who forgot, run `sudo ./install.sh --reconfigure` and
answer **n** to "Keep ...'s current password?".

    journalctl -u homelabmgr-api -f                       # API log
    journalctl -t homelabmgr-watchdog                     # what the watchdog restarted, and when
    sudo -u homelabmgr python3 /opt/homelabmgr/collect.py # run a full check by hand
    sudo -u homelabmgr ssh -i ~homelabmgr/.ssh/homelabmgr_ed25519 homelabmgr@<vm> true   # test key login
    sudo python3 /opt/homelabmgr/nginxsite.py apply       # rewrite the nginx site from /etc/homelabmgr.conf

On a Windows VM, sshd's reasons for refusing a login are in Event Viewer under
*Applications and Services Logs → OpenSSH → Operational*.

## Quick search

Ctrl+K (⌘K on a Mac), "/" when you're not typing, or the Search button by the gear (an icon on a phone) opens a
search box. It finds VMs and containers, servers (ESXi hosts and clusters, Proxmox nodes and clusters, TrueNAS,
the UPS: everything on the Servers tab), the Apps tab's links, the tabs and their sections (Weekly Summary,
Shutdown Plan, DNS...) and the Settings pages, by any part of the name, a VM's address or an app's URL. Arrows
move, Enter opens (an app opens in a new tab), Esc closes. With nothing typed it shows the tabs and the VMs that
need you.

## Adding a tab (for development)

The page is a shell plus one script per tab, all plain JavaScript (no build step):

- web/index.html: the shell markup, plus one `<div id="...-view" class="tab-view">`
  per tab, and `<script src="js/<tab>.js">` after core.js.
- web/js/core.js: sign-in, the top bar and tabs, Settings, About/upgrades and
  helpers (`$`, `esc`, `api`, `toast`, `ask`, `openModal`...). Defines `App`.
- web/js/<tab>.js: the tab. It registers itself:

      App.registerTab({ id: "dns", label: "DNS", view: "dns-view",
        start() {}, stop() {}, reset() {}, refresh() {}, render() {}, onShow() {} });
      App.registerSettings({ title: "DNS", items: [["dns-zones", "Zones"]], onOpen() {} });

  A tab with sections of its own can list them as `pages: [["weekly", "Weekly Summary"], ...]` in
  `registerTab`, opened as `#tab/id`, so quick search finds them; Settings pages are found from `registerSettings`.

  Settings pages are `<section data-tab="dns-zones">` inside `.settings` in
  index.html. The tab's address is `#dns`; the first tab is the default. `first: true`
  puts a tab first (the Dashboard does), and `aliases: ["old"]` keeps an old address working.
  A tab that shows other tabs' data can listen for the `hlm:data` event, which `App.changed()`
  sends when status, history, the UPS or TrueNAS change.
- The Servers tab's pages come from several scripts: web/js/cards.js (the shared card templates, big numbers,
  24-hour graphs and history: vCenter's and Proxmox's pages are both drawn with these, so a layout change is
  made once), vcenter.js (vCenter's hosts, clusters and VMs, power and snapshots), pve.js (Proxmox), vms.js
  (OS-connected VMs, Add VM, updates) and servers.js (the list and phone pages).
- The scripts share their top-level names. `eslint -c tests/lint/eslint.config.mjs web/js` checks them: a name
  nobody defines, one defined in two scripts, unused leftovers.
  A tab can hold sections instead: `App.registerSection({ parent: "network", id: "dns", label: "DNS",
  view: "dns-view", ... })` with the same hooks, and the parent tab (network.js) shows one at a time;
  `App.isSection("dns")` says whether it's the one on screen.
- server/api.py: the API's request handling (`do_GET` / `do_POST`); give a new tab its own
  `/api/<tab>/...` routes. Bigger handlers live beside it: api_areas.py (DNS, Apps links, Sites,
  Monitoring), api_admin.py (accounts, uploads, backups, upgrades), api_jobs.py (jobs on VMs),
  api_addvm.py (adding a VM), api_info.py (settings and shared state). The shutdown plan is
  powerplan.py with plan_conf.py, plan_vc.py and plan_checks.py.
- Headers are in Title Case: page and section titles, side and Settings menu items,
  window and dialog titles, and the titles of fold-out sections ("Where Updates Come
  From"). Short words (a, an, the, and, or, of, in, on, to, for, by, at, from, with)
  stay lowercase unless they come first. Names keep their own spelling (vCenter,
  ESXi, nginx). Buttons, labels and messages stay in sentence case.

## License

Copyright (C) 2026 the HomeLab Manager authors.

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General
Public License as published by the Free Software Foundation, either version 3 of the License, or (at your
option) any later version. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See LICENSE for
the full text.
