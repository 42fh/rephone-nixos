/* SPDX-License-Identifier: GPL-2.0-or-later */
/* MT6768 Rephone, UART2 over CCIF. */
#include <gmodule.h>
#define _LIBMM_INSIDE_MM
#include <libmm-glib.h>
#include "mm-plugin-common.h"
#include "mm-broadband-modem.h"
#include "mm-base-modem-at.h"
#include "mm-iface-modem.h"
#include "mm-iface-modem-voice.h"
#include "mm-base-call.h"
#include "mm-base-sim.h"
#include "mm-iface-modem-3gpp.h"
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include "mm-base-bearer.h"
#include "mm-port-serial-at.h"

#define MM_TYPE_PLUGIN_REPHONE mm_plugin_rephone_get_type ()
MM_DEFINE_PLUGIN (REPHONE, rephone, Rephone)

typedef struct {
    MMBroadbandModem parent;
    gchar address[16];
    guint netif;
} Rephone;
typedef MMBroadbandModemClass RephoneClass;
static void modem_iface (MMIfaceModemInterface *iface);
static void network_iface (MMIfaceModem3gppInterface *iface);
static void voice_iface (MMIfaceModemVoiceInterface *iface);
G_DEFINE_TYPE_EXTENDED (Rephone, rephone, MM_TYPE_BROADBAND_MODEM, 0,
                        G_IMPLEMENT_INTERFACE (MM_TYPE_IFACE_MODEM, modem_iface)
                        G_IMPLEMENT_INTERFACE (MM_TYPE_IFACE_MODEM_VOICE, voice_iface)
                        G_IMPLEMENT_INTERFACE (MM_TYPE_IFACE_MODEM_3GPP, network_iface))

static void rephone_init (Rephone *self) {}

static void caps (MMIfaceModem *self, GAsyncReadyCallback cb, gpointer data)
{
    g_autoptr(GTask) task = g_task_new (self, NULL, cb, data);
    /* MT6293 only advertises +CGSM via GCAP even in LTE mode. */
    g_task_return_int (task, MM_MODEM_CAPABILITY_GSM_UMTS | MM_MODEM_CAPABILITY_LTE);
}

static MMModemCapability caps_finish (MMIfaceModem *self, GAsyncResult *res, GError **error)
{
    return g_task_propagate_int (G_TASK (res), error);
}

/* Issued by the root transport only after matching the bound ICCID. */
static gboolean data_profile (void)
{
    return g_file_test ("/run/md1-at/redteago", G_FILE_TEST_IS_REGULAR);
}

static gboolean owner_sim (void)
{
    return g_file_test ("/run/md1-at/owner-sim", G_FILE_TEST_IS_REGULAR);
}

static void step (GTask *task);
static void command_done (MMBaseModem *modem, GAsyncResult *res, GTask *task)
{
    GError *error = NULL;
    if (!mm_base_modem_at_command_finish (modem, res, &error)) {
        const char **next = g_task_get_task_data (task);
        if (!data_profile ())
            g_message ("Rephone registration-only step failed: %s (%d)", next[-1], error->code);
        /* RIL discards these initialization responses. Unsupported
         * optional call indications must not block network registration.
         * Do not suppress a transport error, or failures on power/APN. */
        if (!data_profile () && error->domain == MM_MOBILE_EQUIPMENT_ERROR &&
            (g_str_equal (next[-1], "+CMOD=0") ||
             g_str_equal (next[-1], "+ECPI=4294967295") ||
             g_str_equal (next[-1], "+EVOCD=1") ||
             g_str_equal (next[-1], "S0=0"))) {
            g_error_free (error);
            step (task);
            return;
        }
        g_task_return_error (task, error);
        g_object_unref (task);
        return;
    }
    step (task);
}

static void step (GTask *task)
{
    const char **cmds = g_task_get_task_data (task);
    if (!*cmds) {
        g_task_return_boolean (task, TRUE);
        g_object_unref (task);
        return;
    }
    g_task_set_task_data (task, cmds+1, NULL);
    /* MT6293 requestRadioPower uses a slot bitmap. Only the intact
     * owner bootstrap verifies two ready identities for this marker. */
    const char *command = *cmds;
    if (g_str_equal (command, "+EFUN=1") &&
        g_file_test ("/run/md1-at/dual-ready", G_FILE_TEST_IS_REGULAR) &&
        g_file_test ("/run/md1-at/slot2-present", G_FILE_TEST_IS_REGULAR) &&
        !g_file_test ("/run/md1-at/slot2-empty", G_FILE_TEST_IS_REGULAR))
        command = "+EFUN=3";
    mm_base_modem_at_command (g_task_get_source_object (task), command,
                              g_str_has_prefix (*cmds, "+COPS=1") || g_str_equal (*cmds, "+COPS=0") ? 90 : 12,
                              FALSE, (GAsyncReadyCallback)command_done, task);
}

static void power_up (MMIfaceModem *self, GAsyncReadyCallback cb, gpointer data)
{
    /* RmcCallControlCommonRequestHandler, 0x410f78..0x4110b4 in the
     * pinned stock libmtk-ril. Keep auto-answer off. Leave call waiting
     * and caller ID to ModemManager. Do not opt into EAIC screening. */
    static const char *automatic[] = {
        "+COPS=3,2", "+CMOD=0", "S0=0", "+ECPI=4294967295", "+EVOCD=1",
        "+EFUN=1", NULL
    };
    /* O2 attach profile for the enrolled RedteaGO subscription.
     * EAPNACT below uses the data APN supplied by NetworkManager. */
    static const char *cmds[] = {
        "+COPS=3,2", "+CGDCONT=1,\"IPV4V6\",\"orange.fr\"",
        "+EIAAPN=\"orange.fr\",0,\"IPV4V6\",\"IPV4V6\",0,\"\",\"\"",
        "+EFUN=1", "+EDALLOW=1", "+COPS=1,2,\"26203\",7", NULL
    };
    GTask *task = g_task_new (self, NULL, cb, data);
    static const char *owner[] = { "+COPS=3,2", "+EFUN=1", "+EDALLOW=1", NULL };
    g_task_set_task_data (task, owner_sim () ? owner : (data_profile () ? cmds : automatic), NULL);
    step (task);
}

static void power_down (MMIfaceModem *self, GAsyncReadyCallback cb, gpointer data)
{
    static const char *cmds[] = { "+EFUN=0", NULL };
    GTask *task = g_task_new (self, NULL, cb, data);
    g_task_set_task_data (task, cmds, NULL);
    step (task);
}

static gboolean power_finish (MMIfaceModem *self, GAsyncResult *res, GError **error)
{
    return g_task_propagate_boolean (G_TASK (res), error);
}

static void register_operator (MMIfaceModem3gpp *self, const gchar *id, GCancellable *cancel,
                               GAsyncReadyCallback cb, gpointer data)
{
    static const char *cmds[] = { "+COPS=1,2,\"26203\",7", NULL };
    GTask *task = g_task_new (self, cancel, cb, data);
    static const char *automatic[] = { "+COPS=0", NULL };
    static const char *gsm[] = { "+COPS=1,2,\"26203\",0", NULL };
    if (owner_sim ()) {
        if (id && *id) {
            g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                     "Use automatic operator selection");
            g_object_unref (task);
            return;
        }
        g_task_set_task_data (task, automatic, NULL);
        step (task);
        return;
    }
    if (!data_profile ()) {
        /* Only the owner-selected test card. Request the home network
         * explicitly to test circuit-switched registration without APN. */
        if (id && *id && !g_str_equal (id, "26203")) {
            g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                     "Only automatic or 26203 registration on test SIM");
            g_object_unref (task);
            return;
        }
        g_task_set_task_data (task, id && *id ? gsm : automatic, NULL);
        step (task);
        return;
    }
    if (id && *id && !g_str_equal (id, "26203")) {
        g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                 "Only O2 Germany LTE is qualified on this profile");
        g_object_unref (task);
        return;
    }
    g_task_set_task_data (task, cmds, NULL);
    step (task);
}

static void network_iface (MMIfaceModem3gppInterface *iface)
{
    iface->register_in_network = register_operator;
}

/* MT6293 accepts +CLCC=? but returned zero rows on five successive
 * polls while the same incoming call was still ringing. Keep the parent
 * capability probe and rely on RING/CLIP, ATA and NO CARRIER instead. */
static MMIfaceModemVoiceInterface *parent_voice;

static gboolean voice_check_finish (MMIfaceModemVoice *self, GAsyncResult *res,
                                    GError **error)
{
    if (!parent_voice->check_support_finish (self, res, error))
        return FALSE;
    g_object_set (self,
                  MM_IFACE_MODEM_VOICE_PERIODIC_CALL_LIST_CHECK_DISABLED, TRUE,
                  MM_IFACE_MODEM_VOICE_INDICATION_CALL_LIST_RELOAD_ENABLED, FALSE,
                  NULL);
    return TRUE;
}

/* Android GSM requests +CLCCS before falling back to +CLCC. Observe
 * only the number of rows. A failed query must not dismiss a live ring. */
static void gsm_list_ready (MMBaseModem *self, GAsyncResult *res, gpointer data)
{
    g_autoptr(GError) error = NULL;
    const gchar *response = mm_base_modem_at_command_finish (self, res, &error);
    guint count = 0;
    if (response) {
        g_auto(GStrv) rows = g_strsplit (response, "\n", -1);
        for (gchar **line = rows; *line; line++) {
            if (g_str_has_prefix (g_strstrip (*line), "+CLCCS:"))
                count++;
        }
    }
    g_message ("Rephone GSM list ok=%u rows=%u error=%d",
               response != NULL, count, error ? error->code : 0);
}

static void progress_event (MMPortSerialAt *port, GMatchInfo *match, gpointer data)
{
    g_autofree char *event = g_match_info_fetch (match, 1);
    g_message ("Rephone ECPI event=%s", event);
}

static MMBaseCall *voice_create_call (MMIfaceModemVoice *self,
                                      MMCallDirection direction, const gchar *number)
{
    if (direction == MM_CALL_DIRECTION_INCOMING && !data_profile ())
        mm_base_modem_at_command (MM_BASE_MODEM (self), "+CLCCS", 2, FALSE,
                                  (GAsyncReadyCallback)gsm_list_ready, NULL);
    /* Match the generic non-CLCC path. Each ring refreshes the 10s
     * timeout until the user accepts or declines. */
    return mm_base_call_new (MM_BASE_MODEM (self), direction, number, FALSE, FALSE, FALSE);
}

static void voice_iface (MMIfaceModemVoiceInterface *iface)
{
    parent_voice = g_type_interface_peek_parent (iface);
    iface->check_support_finish = voice_check_finish;
    iface->create_call = voice_create_call;
}

static void indication (MMPortSerialAt *port, GMatchInfo *match, gpointer data)
{
    Rephone *self = data;
    g_autofree char *id = g_match_info_fetch (match, 1);
    g_autofree char *ip = g_match_info_fetch (match, 2);
    self->netif = g_ascii_strtoull (id, NULL, 10) % 100;
    g_strlcpy (self->address, ip, sizeof self->address);
}

static void setup_ports (MMBroadbandModem *modem)
{
    g_autoptr(GRegex) pattern = g_regex_new (
        "\\r\\n\\+EIF: *([0-9]{1,6}), *\"?ifup\"?,[^,]*, *\"?([0-9.]{7,15})\"?[^\\r\\n]*\\r\\n",
        G_REGEX_RAW | G_REGEX_CASELESS, 0, NULL);
    g_autoptr(GRegex) progress = g_regex_new (
        "\\r\\n\\+ECPI: *[0-9]{1,3}, *([0-9]{1,3}),[^\\r\\n]*\\r\\n",
        G_REGEX_RAW | G_REGEX_CASELESS, 0, NULL);
    MM_BROADBAND_MODEM_CLASS (rephone_parent_class)->setup_ports (modem);
    mm_port_serial_at_add_unsolicited_msg_handler (
        mm_base_modem_peek_port_primary (MM_BASE_MODEM (modem)), progress,
        progress_event, modem, NULL);
    mm_port_serial_at_add_unsolicited_msg_handler (
        mm_base_modem_peek_port_primary (MM_BASE_MODEM (modem)), pattern,
        indication, modem, NULL);
}

static void rephone_class_init (RephoneClass *klass)
{
    klass->setup_ports = setup_ports;
}

/* The supervisor owns the kernel control socket for the lifetime of MD1.
 * IPON selects a CLDMA interface. NetworkManager owns all IP configuration. */
static gboolean set_link (Rephone *modem, gboolean up)
{
    struct sockaddr_un path = { .sun_family = AF_UNIX, .sun_path = "/run/md1-at/control" };
    struct timeval limit = { .tv_usec = 500000 };
    guint8 msg[9] = "IPOFF";
    char ack[8];
    int fd;
    gboolean ok;
    int len = up ? 9 : 5;

    if (up) {
        if (modem->netif > 20 || modem->netif == 8 ||
            inet_pton (AF_INET, modem->address, msg+4) != 1)
            return FALSE;
        memcpy (msg, "IPON", 4);
        msg[8] = modem->netif;
    }
    fd = socket (AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return FALSE;
    ok = setsockopt (fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit) == 0 &&
         setsockopt (fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof limit) == 0 &&
         connect (fd, (struct sockaddr *)&path, sizeof path) == 0 &&
         send (fd, msg, len, MSG_NOSIGNAL) == len &&
         recv (fd, ack, sizeof ack, 0) == 2 && !memcmp (ack, "OK", 2);
    close (fd);
    return ok;
}

typedef struct {
    MMBaseBearer parent;
    MMPort *port;
} RephoneBearer;
typedef MMBaseBearerClass RephoneBearerClass;
G_DEFINE_TYPE (RephoneBearer, rephone_bearer, MM_TYPE_BASE_BEARER)

typedef struct {
    Rephone *modem;
    GError *failure;
    guint tries;
} Activation;

static void activation_free (Activation *a)
{
    g_clear_object (&a->modem);
    g_clear_error (&a->failure);
    g_free (a);
}

static GTask *operation (MMBaseBearer *self, GCancellable *cancel, GAsyncReadyCallback cb, gpointer data)
{
    Activation *a = g_new0 (Activation, 1);
    GTask *task = g_task_new (self, cancel, cb, data);
    g_object_get (self, MM_BASE_BEARER_MODEM, &a->modem, NULL);
    g_task_set_task_data (task, a, (GDestroyNotify)activation_free);
    return task;
}

static void disconnected (MMBaseModem *modem, GAsyncResult *res, GTask *task)
{
    Activation *a = g_task_get_task_data (task);
    RephoneBearer *self = g_task_get_source_object (task);
    GError *error = NULL;
    const char *reply = mm_base_modem_at_command_finish (modem, res, &error);
    if (reply && g_regex_match_simple ("\\+CGACT: *[0-9]+, *1", reply, 0, 0))
        g_set_error_literal (&error, MM_CORE_ERROR, MM_CORE_ERROR_FAILED, "Bearer still active");
    if (self->port) {
        mm_port_set_connected (self->port, FALSE);
        g_clear_object (&self->port);
    }
    if (error)
        g_task_return_error (task, error);
    else if (a->failure)
        g_task_return_error (task, g_steal_pointer (&a->failure));
    else
        g_task_return_boolean (task, TRUE);
    g_object_unref (task);
}

static void check_down (MMBaseModem *modem, GAsyncResult *res, GTask *task)
{
    g_autoptr(GError) error = NULL;
    mm_base_modem_at_command_finish (modem, res, &error);
    mm_base_modem_at_command (modem, "+CGACT?", 12, FALSE,
                              (GAsyncReadyCallback)disconnected, task);
}

static void release (GTask *task)
{
    Activation *a = g_task_get_task_data (task);
    if (!set_link (a->modem, FALSE) && !a->failure)
        g_set_error_literal (&a->failure, MM_CORE_ERROR, MM_CORE_ERROR_FAILED, "IPOFF failed");
    mm_base_modem_at_command (MM_BASE_MODEM (a->modem), "+EAPNACT=0,0,1", 30, FALSE,
                              (GAsyncReadyCallback)check_down, task);
}

static void disconnect_bearer (MMBaseBearer *self, GAsyncReadyCallback cb, gpointer data)
{
    release (operation (self, NULL, cb, data));
}

static gboolean disconnect_finish (MMBaseBearer *self, GAsyncResult *res, GError **error)
{
    return g_task_propagate_boolean (G_TASK (res), error);
}

static gboolean address_matches (const gchar *reply, const gchar *ip)
{
    g_autoptr(GRegex) pattern = g_regex_new ("\\+CGPADDR: *0, *\"?([0-9.]+)\"?(?:,|\\s|$)", 0, 0, NULL);
    g_autoptr(GMatchInfo) match = NULL;
    g_autofree char *value = NULL;
    if (!reply || !*ip || !g_regex_match (pattern, reply, 0, &match))
        return FALSE;
    value = g_match_info_fetch (match, 1);
    return g_str_equal (value, ip);
}

static gboolean query_address (gpointer data);
static void address_ready (MMBaseModem *base, GAsyncResult *res, GTask *task)
{
    Activation *a = g_task_get_task_data (task);
    Rephone *modem = a->modem;
    RephoneBearer *self = g_task_get_source_object (task);
    g_autoptr(MMBearerIpConfig) ip = NULL;
    const char *dns[] = { "1.1.1.1", NULL };
    const char *reply = mm_base_modem_at_command_finish (base, res, &a->failure);
    if (reply && !address_matches (reply, modem->address) && a->tries < 6) {
        g_timeout_add (500, query_address, task);
        return;
    }
    if (a->failure || g_cancellable_set_error_if_cancelled (g_task_get_cancellable (task), &a->failure))
        goto fail;
    if (!address_matches (reply, modem->address)) {
        g_set_error_literal (&a->failure, MM_CORE_ERROR, MM_CORE_ERROR_FAILED, "EIF and CGPADDR mismatch");
        goto fail;
    }
    self->port = mm_base_modem_get_best_data_port (base, MM_PORT_TYPE_NET);
    if (!self->port || !set_link (modem, TRUE)) {
        g_set_error_literal (&a->failure, MM_CORE_ERROR, MM_CORE_ERROR_FAILED, "No IPv4 link");
        goto fail;
    }
    mm_port_set_connected (self->port, TRUE);
    ip = mm_bearer_ip_config_new ();
    mm_bearer_ip_config_set_method (ip, MM_BEARER_IP_METHOD_STATIC);
    mm_bearer_ip_config_set_address (ip, modem->address);
    mm_bearer_ip_config_set_prefix (ip, 32);
    mm_bearer_ip_config_set_mtu (ip, 1400);
    mm_bearer_ip_config_set_dns (ip, dns);
    g_task_return_pointer (task, mm_bearer_connect_result_new (self->port, ip, NULL),
                           (GDestroyNotify)mm_bearer_connect_result_unref);
    g_object_unref (task);
    return;
fail:
    release (task);
}

static gboolean query_address (gpointer data)
{
    GTask *task = data;
    Activation *a = g_task_get_task_data (task);
    a->tries++;
    mm_base_modem_at_command (MM_BASE_MODEM (a->modem), "+CGPADDR=0", 12, FALSE,
                              (GAsyncReadyCallback)address_ready, task);
    return G_SOURCE_REMOVE;
}

static void activated (MMBaseModem *base, GAsyncResult *res, GTask *task)
{
    Activation *a = g_task_get_task_data (task);
    if (!mm_base_modem_at_command_finish (base, res, &a->failure))
        release (task);
    else
        g_timeout_add (1200, query_address, task);
}

static void connect_bearer (MMBaseBearer *self, GCancellable *cancel,
                            GAsyncReadyCallback cb, gpointer data)
{
    GTask *task = operation (self, cancel, cb, data);
    Activation *a = g_task_get_task_data (task);
    MMBearerProperties *props = mm_base_bearer_peek_config (self);
    const char *apn = mm_bearer_properties_get_apn (props);
    g_autofree char *cmd = NULL;
    MMBearerIpFamily family = mm_bearer_properties_get_ip_type (props);
    if (!data_profile () && !owner_sim ()) {
        g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                 "Data disabled on registration-only SIM");
        g_object_unref (task);
        return;
    }
    if (family != MM_BEARER_IP_FAMILY_NONE && !(family & MM_BEARER_IP_FAMILY_IPV4)) {
        g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                 "Only an IPv4 data bearer is supported");
        g_object_unref (task);
        return;
    }
    if (!apn || !g_regex_match_simple ("^[a-zA-Z0-9][a-zA-Z0-9.-]{0,99}\\z", apn, 0, 0) ||
        mm_bearer_properties_get_user (props) || mm_bearer_properties_get_password (props)) {
        g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_INVALID_ARGS,
                                 "Expected APN without credentials");
        g_object_unref (task);
        return;
    }
    a->modem->address[0] = 0;
    cmd = g_strdup_printf ("+EAPNACT=1,\"%s\",\"default\",0", apn);
    mm_base_modem_at_command (MM_BASE_MODEM (a->modem), cmd, 60, FALSE,
                              (GAsyncReadyCallback)activated, task);
}

static MMBearerConnectResult *connect_finish (MMBaseBearer *self, GAsyncResult *res, GError **error)
{
    return g_task_propagate_pointer (G_TASK (res), error);
}

static void rephone_bearer_init (RephoneBearer *self) {}
static void dispose (GObject *object)
{
    RephoneBearer *self = (RephoneBearer *)object;
    g_clear_object (&self->port);
    G_OBJECT_CLASS (rephone_bearer_parent_class)->dispose (object);
}

static void rephone_bearer_class_init (RephoneBearerClass *klass)
{
    G_OBJECT_CLASS (klass)->dispose = dispose;
    klass->connect = connect_bearer;
    klass->connect_finish = connect_finish;
    klass->disconnect = disconnect_bearer;
    klass->disconnect_finish = disconnect_finish;
}

static void create_bearer (MMIfaceModem *self, MMBearerProperties *props,
                           GAsyncReadyCallback cb, gpointer data)
{
    g_autoptr(GTask) task = g_task_new (self, NULL, cb, data);
    MMBaseBearer *bearer = g_object_new (rephone_bearer_get_type (),
                                        MM_BASE_BEARER_MODEM, self,
                                        MM_BASE_BEARER_CONFIG, props, NULL);
    mm_base_bearer_export (bearer);
    g_task_return_pointer (task, bearer, g_object_unref);
}

static void families (MMIfaceModem *self, GAsyncReadyCallback cb, gpointer data)
{
    g_autoptr(GTask) task = g_task_new (self, NULL, cb, data);
    g_task_return_int (task, MM_BEARER_IP_FAMILY_IPV4);
}

static MMBearerIpFamily families_finish (MMIfaceModem *self, GAsyncResult *res, GError **error)
{
    return g_task_propagate_int (G_TASK (res), error);
}
/* MT6293 maps physical slot 1 to the only AT port exported by this
 * transport. Boot-time presence on slot 2 does not grant it AT access.
 * Follow the ModemManager 1.24.2 Cinterion slot model for inactive SIMs. */
static void free_slot (gpointer sim)
{
    if (sim)
        g_object_unref (sim);
}

static void load_slots (MMIfaceModem *self, GAsyncReadyCallback cb, gpointer data)
{
    g_autoptr(GTask) task = g_task_new (self, NULL, cb, data);
    gboolean present = g_file_test ("/run/md1-at/slot2-present", G_FILE_TEST_IS_REGULAR);
    gboolean empty = g_file_test ("/run/md1-at/slot2-empty", G_FILE_TEST_IS_REGULAR);

    if (present == empty) {
        g_task_return_new_error (task, MM_CORE_ERROR, MM_CORE_ERROR_UNSUPPORTED,
                                 "No verified Rephone slot map");
        return;
    }
    g_task_return_int (task, present ? 2 : 1);
}

static gboolean load_slots_finish (MMIfaceModem *self, GAsyncResult *res,
                                   GPtrArray **slots, guint *primary, GError **error)
{
    gssize populated = g_task_propagate_int (G_TASK (res), error);
    MMBaseModem *modem = MM_BASE_MODEM (self);

    if (populated < 0)
        return FALSE;
    *slots = g_ptr_array_new_full (2, free_slot);
    *primary = 1;
    g_ptr_array_add (*slots, mm_base_sim_new_initialized (modem, 1, TRUE,
                                                          NULL, NULL, NULL, NULL, NULL, NULL));
    g_ptr_array_add (*slots, populated == 2 ?
                     mm_base_sim_new_initialized (modem, 2, FALSE,
                                                  NULL, NULL, NULL, NULL, NULL, NULL) : NULL);
    return TRUE;
}

static void modem_iface (MMIfaceModemInterface *iface)
{
    iface->load_sim_slots = load_slots;
    iface->load_sim_slots_finish = load_slots_finish;
    iface->create_bearer = create_bearer;
    iface->load_supported_ip_families = families;
    iface->load_supported_ip_families_finish = families_finish;
    iface->load_current_capabilities = caps;
    iface->load_current_capabilities_finish = caps_finish;
    iface->modem_power_up = power_up;
    iface->modem_power_up_finish = power_finish;
    iface->modem_power_down = power_down;
    iface->modem_power_down_finish = power_finish;
}

static MMBaseModem *
create_modem (MMPlugin *self, const gchar *uid, const gchar *physdev,
              const gchar **drivers, guint16 vendor, guint16 product,
              guint16 subvendor, guint16 subproduct, GList *probes, GError **error)
{
    return g_object_new (rephone_get_type (),
                         MM_BASE_MODEM_DEVICE, uid,
                         MM_BASE_MODEM_PHYSDEV, physdev,
                         MM_BASE_MODEM_DRIVERS, drivers,
                         MM_BASE_MODEM_PLUGIN, mm_plugin_get_name (self),
                         MM_BASE_MODEM_VENDOR_ID, vendor,
                         MM_BASE_MODEM_PRODUCT_ID, product,
                         MM_BASE_MODEM_DATA_TTY_SUPPORTED, FALSE,
                         MM_BASE_MODEM_DATA_NET_SUPPORTED, TRUE, NULL);
}

MM_PLUGIN_NAMED_CREATOR_SCOPE MMPlugin *
mm_plugin_create_rephone (void)
{
    static const gchar *subsystems[] = { "wwan", "net", NULL };
    static const gchar *drivers[] = { "rephone-md1", NULL };

    return g_object_new (MM_TYPE_PLUGIN_REPHONE,
                         MM_PLUGIN_NAME, MM_MODULE_NAME,
                         MM_PLUGIN_ALLOWED_SUBSYSTEMS, subsystems,
                         MM_PLUGIN_ALLOWED_DRIVERS, drivers,
                         MM_PLUGIN_ALLOWED_AT, TRUE, NULL);
}

static void mm_plugin_rephone_init (MMPluginRephone *self) {}
static void mm_plugin_rephone_class_init (MMPluginRephoneClass *klass)
{
    MM_PLUGIN_CLASS (klass)->create_modem = create_modem;
}
