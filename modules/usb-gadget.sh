set -eu

gadget=/sys/kernel/config/usb_gadget/rephone
for _attempt in $(seq 1 25); do
    for controller in /sys/class/udc/*; do
        [ -d "${controller}" ] || continue
        function=$(cat "${controller}/function")
        if [ -e /sys/class/net/usb0 ]; then
            printf 'USB Ethernet ready on usb0 (UDC %s, function %s)\n' "${controller##*/}" "${function}"
            exit 0
        fi
        if [ -n "${function}" ]; then
            continue
        fi
        mkdir -p "${gadget}"
        cd "${gadget}"
        echo 0x0525 > idVendor
        echo 0xa4a2 > idProduct
        mkdir -p strings/0x409 configs/c.1 functions/rndis.usb0
        tr -d '\000' < /sys/firmware/devicetree/base/serial-number > strings/0x409/serialnumber
        echo Rephone > strings/0x409/product
        echo 02:16:42:00:00:01 > functions/rndis.usb0/dev_addr
        echo 02:16:42:00:00:02 > functions/rndis.usb0/host_addr
        ln -sfn functions/rndis.usb0 configs/c.1/rndis.usb0
        echo "${controller##*/}" > UDC
    done
    sleep 1
done
echo 'USB Ethernet did not create usb0' >&2
exit 1
