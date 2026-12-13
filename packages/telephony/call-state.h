// SPDX-License-Identifier: LGPL-2.1-or-later
static void
audio_button_setup (GtkToggleButton *button, const char *name)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_VERTICAL, 1);
  GtkWidget *image = gtk_image_new ();
  GtkWidget *label = gtk_label_new ("…");

  gtk_widget_set_name (GTK_WIDGET (button), name);
  gtk_widget_set_valign (box, GTK_ALIGN_CENTER);
  gtk_image_set_pixel_size (GTK_IMAGE (image), 24);
#if GTK_MAJOR_VERSION >= 4
  gtk_box_append (GTK_BOX (box), image);
  gtk_box_append (GTK_BOX (box), label);
  gtk_button_set_child (GTK_BUTTON (button), box);
#else
  gtk_container_remove (GTK_CONTAINER (button), gtk_bin_get_child (GTK_BIN (button)));
  gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), label, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  gtk_widget_show_all (box);
#endif
  g_object_set_data (G_OBJECT (button), "audio-image", image);
  g_object_set_data (G_OBJECT (button), "audio-label", label);
}

static void
audio_button_sync (CuiCallDisplay *self, GtkToggleButton *button)
{
  gboolean mic = button == self->mute;
  g_autoptr (GVariant) value = g_dbus_proxy_get_cached_property (
    self->audio_proxy, mic ? "MicState" : "SpeakerState");
  guint state = value ? g_variant_get_uint32 (value) : 255;
  gboolean active = mic ? state == CALL_AUDIO_MIC_OFF : state == CALL_AUDIO_SPEAKER_ON;
  GtkImage *image = g_object_get_data (G_OBJECT (button), "audio-image");
  GtkLabel *label = g_object_get_data (G_OBJECT (button), "audio-label");
  const char *icon = mic ? (active ? "microphone-sensitivity-muted-symbolic"
                                   : "microphone-sensitivity-high-symbolic")
                         : "audio-speakers-symbolic";

  self->syncing_audio = TRUE;
  gtk_toggle_button_set_active (button, active);
  self->syncing_audio = FALSE;
  gtk_widget_set_sensitive (GTK_WIDGET (button), state <= 1);
  g_object_set (image, "icon-name", icon, NULL);
  gtk_label_set_text (label, state > 1 ? "…" :
                      mic ? (active ? "Muted" : "Mic on") :
                            (active ? "On" : "Off"));
  gtk_widget_set_tooltip_text (GTK_WIDGET (button),
                               mic ? (active ? "Unmute" : "Mute") :
                                     (active ? "Turn speaker off" : "Turn speaker on"));
}

static void
audio_state_changed (GDBusProxy *proxy, GVariant *changed,
                     const gchar * const *invalidated, CuiCallDisplay *self)
{
  audio_button_sync (self, self->mute);
  audio_button_sync (self, self->speaker);
}

static void
audio_state_init (CuiCallDisplay *self)
{
  const char *name = "org.mobian_project.CallAudio";

  self->audio_proxy = g_dbus_proxy_new_for_bus_sync (
    G_BUS_TYPE_SESSION, G_DBUS_PROXY_FLAGS_DO_NOT_AUTO_START, NULL,
    name, "/org/mobian_project/CallAudio", name, NULL, NULL);
  if (!self->audio_proxy)
    return;
  audio_button_setup (self->mute, "rephone-mic");
  audio_button_setup (self->speaker, "rephone-speaker");
  g_signal_connect_object (self->audio_proxy, "g-properties-changed",
                           G_CALLBACK (audio_state_changed), self, 0);
  audio_state_changed (self->audio_proxy, NULL, NULL, self);
}
