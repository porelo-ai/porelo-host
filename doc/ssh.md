# SSH access

You reach a Porelo host with SSH on port 22, with your key and nothing else. Your key comes from your card in the
organization, whose signed state the host follows.

In detail: [SSH access in detail](ssh-details.md).

## You want to log in

- **Port 22 only.** The host accepts SSH on TCP port 22 of its public interfaces.
- **A key, never a password.** Password and keyboard-interactive logins are turned off.
- **Your key is written for you.** The host keeps each account's keys in `/etc/ssh/authorized_keys/<login>`, owned by
  root, and writes them from the organization when it follows it.
- **A revoked key stops working.** The host also keeps a list of revoked keys, `/etc/ssh/porelo-revoked.krl`.

## You want to log in as root

1. Setup pins the host admin's key in root's `authorized_keys` in the SSH folder.
2. Once the host follows the organization, root's keys are the organization's current host admins. A new host admin
   gets in from that follow on.
3. You are an Organization Admin and need root: list yourself as that machine's admin. That is a signed change anyone
   can read.

## You want Porelo on your computer to reach the host

Porelo on your computer reaches your Porelo daemon on the host through SSH socket forwarding. Only members of the
group `porelo-people` may forward this way.

- **Your return socket** is `/run/porelo-host/people/<login>/return.sock`, in a folder only you can open.
- **Your daemon** is reached beside it as `porelod.sock`, so the tunnel needs only your login.
- **Your SSH agent stays at home.** `ssh -A` gives a session no agent.

## A login closed at once

You try to log in, and the connection closes at once with no reason given. One of these appears:

    Connection closed by 203.0.113.5 port 22
    kex_exchange_identification: read: Connection reset by peer
    Connection reset by 203.0.113.5 port 22

The host has refused your address for a while, after failed logins or many connections from it. A session you
already have open is not touched, so keep one if you have it.

1. **Wait**: often about 20 seconds, at most 10 minutes. Trying again at once does not help.
2. **Then try again** with the key that belongs.
3. **You are the host admin** and still in a session, or at the provider's console: read `journalctl -u ssh`. It names
   the address and the reason after "penalty".
