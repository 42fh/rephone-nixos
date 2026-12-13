"""Rephone slot 1 AT control. Never emit raw variable strings."""
import csv
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
import time


def event(kind, **fields):
    entry = json.dumps(dict(monotonic_ns=time.monotonic_ns(), event=kind, **fields))
    print(entry, flush=True)


def small(field):
    return int(field) if re.fullmatch('[0-9]{1,2}', field) else None


status={}
interface={}
active=set()
addresses={}
profiles=set()
slots={}
slot_state={}
mapping={}
matched=set()
sim_ready=False


def report(index, line):
    global sim_ready
    name, _, data = line.partition(':')
    if name in ('+CGEV','+EIF','+EAPN','+EAPNSTATE','+EIP','+EACT'):
        fields=data.strip().split(',')
        if name=='+EIF':
            values=next(csv.reader([data.strip()],skipinitialspace=True))
            if len(values)>=2 and re.fullmatch('[0-9]{1,6}',values[0]):
                ident=int(values[0])
                op=values[1].lower()
                if op in ('ifup','ifdown','mtu'):
                    event('interface',index=index,op=op,transaction=ident,netif=ident%100)
                    if op=='ifup' and len(values)>=4:
                        interface.update(ident=ident,addr=values[3])
        event('indication',index=index,tag=name,widths=list(map(len,fields)),
              small=[small(f.strip()) for f in fields])
        return
    if name in ('+CGACT','+CGCONTRDP','+CGPADDR','+EPDN','+EAPNACT'):
        parts=next(csv.reader([data.strip()],skipinitialspace=True))
        cid=small(parts[0]) if parts else None
        status[name]=parts
        if name=='+CGACT' and parts[1]=='1':
            active.add(cid)
        if name=='+EPDN' and len(parts)>=4 and parts[1].lower()=='addr' and cid==0:
            try:
                addr=ipaddress.IPv4Address(parts[3])
                if not (addr.is_unspecified or addr.is_loopback or addr.is_multicast):
                    addresses[cid]=str(addr)
            except ValueError:
                pass
        if name=='+CGPADDR' and len(parts)>1:
            try:
                addr=ipaddress.IPv4Address(parts[1])
                if not (addr.is_unspecified or addr.is_loopback or addr.is_multicast):
                    addresses[cid]=str(addr)
            except ValueError:
                pass
        event('bearer',index=index,kind_at=name,cid=cid,
              active=small(parts[1]) if name=='+CGACT' and len(parts)>1 else None,
              profile=any(p.lower().split('.')[:2]==['orange','fr'] for p in parts),
              widths=[len(f) for f in parts],ipv4_fields=[i for i,f in enumerate(parts)
              if re.fullmatch(r'[0-9]{1,3}(?:[.][0-9]{1,3}){3}',f) and f!='0.0.0.0'])
        return
    if name == '+ICCID':
        value=data.strip(' "').rstrip('Ff')
        matched.clear()
        if re.fullmatch('[0-9]{18,22}',value):
            matched.update(n for n,ids in slots.items() if value in ids)
        event('identity',index=index,matching_slots=sorted(matched))
        return
    if name == '+CGDCONT':
        parts=next(csv.reader([data.strip()],skipinitialspace=True))
        if len(parts)>=3:
            if parts[2].lower()=='orange.fr':
                profiles.add(small(parts[0]))
            event('context',index=index,cid=small(parts[0]),has_apn=bool(parts[2]),profile_match=parts[2].lower()=='orange.fr')
        return
    if name == '+COPS' and data.strip().startswith('('):
        for row in re.findall(r'\(([^()]+)\)',data):
            cols=next(csv.reader([row],skipinitialspace=True))
            if len(cols)>=5 and re.fullmatch('[0-9]{5,6}',cols[3]):
                event('operator',index=index,status=small(cols[0]),plmn=cols[3],act=small(cols[4]))
        return
    if name not in ('+CEER','+ES3G','+EDALLOW','+CREG','+CGREG','+CGATT','+ERAT','+EGTYPE','+ESLOTSINFO', '+CPIN', '+CEREG', '+COPS', '+CFUN',
                    '+EFUN', '+ESIMS', '+CSQ', '+EIND', '+ESIM', '+EUSIM'):
        return
    fields = next(csv.reader([data.strip()], skipinitialspace=True))
    values = list(map(small, fields))
    if name=='+CEREG' and len(values)>=5 and values[1] is not None:
        status[name]=(values[:2],values[4])
    if name=='+COPS' and len(fields)>3:
        status[name]=(values[0],fields[2],values[3])
    if name in ('+CGATT','+EFUN'):
        status[name]=values
    if name == '+ESLOTSINFO':
        if len(fields)!=13 or values[0]!=2:
            raise ValueError('unexpected slot layout')
        slot_state.clear()
        matched.clear()
        for n,i in enumerate((1,7),1):
            slot_status=fields[i].removeprefix('+CPIN: ')
            if re.fullmatch(r'\+CME ERROR: *10', slot_status) and not any(fields[i+3:i+6]):
                slot_state[n] = 'empty'
            elif re.fullmatch(r'\+CME ERROR: *14', slot_status):
                slot_state[n] = 'busy'
            elif slot_status.startswith('+CME ERROR'):
                slot_state[n] = 'error'
            elif slot_status in ('READY', 'SIM PIN', 'SIM PUK'):
                slot_state[n] = 'ready' if slot_status == 'READY' else 'present'
            slots[n]={fields[i+5].rstrip('Ff')}
            mapping[n]=(values[i+1],values[i+2],len(fields[i+4]))
            event('slot', index=index, physical=n, active=values[i+1], logical=values[i+2],
                  status=slot_status if re.fullmatch(r'\+CME ERROR: ?[0-9]{1,3}|READY|SIM PIN|SIM PUK',slot_status) else 'other',
                  widths=[len(f) for f in fields[i+3:i+6]])
    elif name == '+CPIN':
        state = data.strip()
        sim_ready = state=='READY'
        event('CPIN', index=index, state=state if state in ('READY','SIM PIN','SIM PUK') else 'other')
    elif name == '+COPS':
        event('COPS', index=index, mode=values[0],
              plmn=fields[2] if len(fields)>2 and values[1]==2 and re.fullmatch('[0-9]{5,6}',fields[2]) else None,
              act=values[3] if len(values)>3 else None)
    elif name == '+CEREG':
        event('CEREG', index=index, values=values[:2], act=values[4] if len(values)>4 else None, reject=values[5:7])
    else:
        event(name, index=index, values=values, widths=[len(f) for f in fields])


def query(port, index, cmd):
    event('TX', index=index, cmd=cmd)
    port.sendall((cmd+'\r').encode())
    deadline=time.monotonic()+(90 if cmd.startswith('AT+COPS=1') else 12)
    line=bytearray()
    while time.monotonic()<deadline:
        port.settimeout(max(.001,deadline-time.monotonic()))
        payload=port.recv(8192)
        if not payload:
            raise ConnectionError('transport closed')
        if len(payload)>=20 and payload[0]>>4==4 and int.from_bytes(payload[2:4],'big')==len(payload):
            continue  # in-flight IPv4 frame during IPOFF
        for byte in payload:
            if byte not in (10,13):
                if len(line)>=4096:
                    raise ValueError('oversize line')
                line.append(byte)
                continue
            result=line.decode('ascii','replace').strip()
            line.clear()
            if result in ('OK','ERROR') or result.startswith('+CME ERROR:'):
                event('final',index=index,result=result if re.fullmatch(r'OK|ERROR|\+CME ERROR: [0-9]{1,3}',result) else 'other error')
                return result
            if result and not result.startswith('AT+') and not result.startswith('+') and index>=25:
                event('other_line',index=index,width=len(result))
            report(index,result)
    raise TimeoutError('no final result')


def enrolled_lte():
    """Only apply the O2 roaming recipe to the locally enrolled eUICC."""
    import subprocess
    if not (sim_ready and matched == {1} and mapping.get(1) == (1, 0, 32)):
        return False
    profile = os.environ.get('MD1_LTE_PROFILE')
    if not profile:
        return False
    result = subprocess.run(
        ['nmcli', '-g', 'gsm.sim-id,gsm.apn,gsm.home-only', 'connection', 'show',
         'uuid', profile],
        capture_output=True, text=True, timeout=10)
    return (result.returncode == 0 and
            result.stdout.splitlines() == [next(iter(slots[1])), 'orange.fr', 'no'])


def owner_sim(directory):
    # Slot 1 only. Do not copy the UART APN or assume its operator.
    if not sim_ready:
        return 'no-ready-sim'
    if matched != {1} or mapping.get(1, ())[:2] != (1, 0):
        raise RuntimeError('slot 1 identity mismatch')
    (directory / 'owner-sim').touch(mode=0o600, exist_ok=False)
    return 'owner-sim'


def publish_slots(directory, dual=False):
    """Expose verified boot-time occupancy only, never subscription identifiers."""
    if not sim_ready or matched != {1} or set(mapping) != {1, 2}:
        return
    if mapping[1][:2] != (1, 0) or mapping[2][:2] != (1, 1):
        return
    # 02785 reports an unclassified first field. CPIN and the separate
    # ICCID match establish the primary unless the status contradicts it.
    if slot_state.get(1) in ('empty', 'error', 'busy'):
        return
    if slot_state.get(2) == 'empty':
        name = 'slot2-empty'
    elif slot_state.get(2) in ('ready','present') and len(slots.get(2, ())) == 1 and re.fullmatch(
            '[0-9]{18,22}', next(iter(slots[2]))):
        name = 'slot2-present'
    else:
        return
    (directory / name).touch(mode=0o600, exist_ok=False)
    if (dual and name == 'slot2-present' and slot_state.get(2) == 'ready'
            and slot_state.get(1) == 'ready' and slots[1].isdisjoint(slots[2])):
        (directory / 'dual-ready').touch(mode=0o600, exist_ok=False)


def settle_secondary(port, index):
    # 02785 may report slot 2 busy while its identity is already populated.
    # Retry only the inventory, before matching the independent primary ICCID.
    for delay in (.5, 1, 2):
        if slot_state.get(2) != 'busy':
            break
        time.sleep(delay)
        slot_state.clear()
        index += 1
        if query(port, index, 'AT+ESLOTSINFO?') != 'OK':
            slot_state.clear()
            break
    return index


def wait_at_ready(port):
    # The control channel can report HS2 before UART2 accepts commands.
    deadline=time.monotonic()+60
    pending=bytearray()
    while time.monotonic()<deadline:
        port.settimeout(max(.001,deadline-time.monotonic()))
        payload=port.recv(8192)
        if not payload:
            raise ConnectionError('transport closed before AT ready')
        for byte in payload:
            if byte in (10,13):
                if re.fullmatch(rb'\+EIND:\s*64',pending.strip()):
                    event('at_ready')
                    return
                pending.clear()
            elif len(pending)<4096:
                pending.append(byte)
            else:
                raise ValueError('oversize startup indication')
    raise TimeoutError('no AT readiness indication')


def main():
    system = Path('/run/booted-system').resolve(strict=True)
    identity = Path('/sys/firmware/devicetree/base/serial-number').read_bytes().rstrip(b'\0')
    enrolled_serial = (Path(os.environ['CREDENTIALS_DIRECTORY']) / 'serial').read_bytes().strip()
    if not enrolled_serial or identity != enrolled_serial or 'nixos-system-' not in system.name:
        raise RuntimeError('unexpected boot environment')
    event('NixOS', system=str(system), boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip())
    os.umask(0o077)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        listener.bind('/run/md1-fs/at')
        listener.listen(1)
        listener.settimeout(120)
        port, _ = listener.accept()
        with port:
            wait_at_ready(port)
            enrolled = False
            initial=('AT+ES3G?','AT+ESADM=3','AT+EPOC','AT+EFUN=0','AT+ESLOTSINFO?','AT+ICCID?','AT+CPIN?',
                     None,'AT+EFUN?','AT+ERAT?','AT+EGTYPE?','AT+CEREG=3')
            index = 0
            for cmd in initial:
                index += 1
                if cmd is None:
                    enrolled = enrolled_lte()
                    cmd = 'AT+ERAT=3,0' if enrolled else 'AT+CFUN?'
                result=query(port,index,cmd)
                if cmd == 'AT+ESLOTSINFO?':
                    if result != 'OK':
                        raise RuntimeError('slot identification failed')
                    index = settle_secondary(port, index)
            import wwan
            directory = Path('/run/md1-at')
            if enrolled:
                (directory / 'redteago').touch(mode=0o600, exist_ok=False)
                mode = 'enrolled-lte'
            else:
                mode = owner_sim(directory)
            publish_slots(directory, dual=True)
            event('wwan_mode', mode=mode)
            wwan.serve(port)
            port.sendall(b'DONE')
            port.settimeout(8)
            while port.recv(8192):
                pass


if __name__=='__main__':
    main()
