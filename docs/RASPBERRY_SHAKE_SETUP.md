# Raspberry Shake setup

SeisStation can receive data in two ways. Both need the computer and the Shake on the same network.

| | UDP DATACAST | SeedLink |
|---|---|---|
| Direction | The Shake sends packets to your computer | Your computer connects to the Shake |
| Default port | 8888 (UDP, editable) | 18000 (TCP) |
| Needs | DATACAST configured on the Shake | The Shake reachable on the network |
| Missed data | Lost packets cannot be re-requested | Resumes from the last sequence number if the server still holds it |

Menu names on the Shake depend on its software version. The official manual is the reference:
<https://manual.raspberryshake.org/udp.html>

## 1. Station details

In **Settings → Station** enter your network code (normally `AM`), station code (shown on the Shake's
web page, `R` followed by four characters), location code (`00`), latitude, longitude, elevation and
instrument model. Coordinates are needed for the local map, distances and USGS matching. The model
selects the nominal sensitivities used for physical units.

## 2. UDP DATACAST

1. Find the IP address of the computer running SeisStation (Windows: `ipconfig`; Linux: `ip addr`).
2. Open `http://rs.local/` (or `http://<Shake IP address>/`) in a web browser.
3. On Shake software v0.15 or newer, open **Settings** and the **DATACAST** section. Add a destination
   with your computer's IP address and port `8888`, save, and let the services restart.
4. On the Shake's command line the same setting is stored as JSON in
   `/opt/settings/user/UDP-data-streams.conf` (a template with the `.tpl` suffix shows the format):

   ```json
   {
     "UDP-destinations": [ {"dest": "MyComputer"} ],
     "MyComputer": {"Hostname": "192.168.1.20", "Port": "8888"}
   }
   ```
5. In SeisStation open **Settings → Raspberry Shake**, set *Acquisition mode* to `udp`, the listen
   address to `0.0.0.0`, the port to the same number, then press **Test connection**
   (UDP DATACAST) while disconnected.
6. Press **Connect**.

Each datagram is text such as `{'EHZ', 1507760140.530, 614, 620, …}`: channel, time of the first sample
(Unix seconds, UTC) and integer counts. The packet carries no station code, so the codes you entered are
used. Leave *UDP sample rate* at `0` to detect it from consecutive packets, or set it (usually 100).

If nothing arrives:

* Allow incoming UDP on the chosen port in the computer's firewall. The Windows installer does not change
  firewall rules; accept the Windows prompt for private networks, or add a rule yourself.
* Make sure no other program is using the port.
* Check that the destination IP address is still correct (DHCP addresses can change).

## 3. SeedLink

1. Set *Acquisition mode* to `seedlink`, the host to `rs.local` or the Shake's IP address and the port to
   `18000`.
2. List the channels your model records, for example `EHZ` (RS1D), `EHZ,EHN,EHE` (RS3D),
   `EHZ,ENZ,ENN,ENE` (RS4D) or add `HDF` for a pressure sensor. Channels that do not exist are simply
   not delivered.
3. Press **Test connection**, then **Connect**.

If `rs.local` cannot be resolved (this depends on multicast DNS), use the IP address.

## 4. Using both

* `failover`: both are received; if the preferred source is silent for the configured time the other one
  takes over, and the preferred one is restored after it has been healthy again. Duplicate samples are
  discarded by channel and time.
* `both`: both are received and you choose the active one with *Preferred source*. Switching takes
  effect immediately and keeps the data already acquired.

## 5. Testing without hardware

Set *Acquisition mode* to `simulation` (or start with `--simulate`). All simulated data are labelled
**SIMULATION**, use the station code `XX.SIMUL` and must never be treated as real ground motion.
