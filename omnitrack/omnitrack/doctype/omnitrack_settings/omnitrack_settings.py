import secrets
import frappe
from frappe import _
from frappe.model.document import Document

from omnitrack.api.virtual_room import HOST_NAME, clean_link, clean_link_rows, link_hosts

class OmniTrackSettings(Document):
	def validate(self):
		if not self.vapid_public_key:
			self.generate_vapid_keys()
		self.validate_links()

	def validate_links(self):
		# Only when it changes, so an older link does not stop someone saving another setting
		hosts = link_hosts(self.virtual_room_link_hosts or "")
		hosts_changed = self.has_value_changed("virtual_room_link_hosts")
		if self.has_value_changed("virtual_room_url") or hosts_changed:
			for host in hosts:
				if not HOST_NAME.fullmatch(host):
					frappe.throw(_("{0} is not a site name. Write it like zoom.us, one per line.").format(frappe.utils.escape_html(host)))
			self.virtual_room_url = clean_link(self.virtual_room_url, hosts)
		clean_link_rows(self, "project_timesheet_policies", "meeting_url", hosts if hosts_changed else None)

	@frappe.whitelist()
	def generate_vapid_keys(self):
		frappe.only_for("System Manager")
		self.vapid_public_key = f"VAPID_PUB_{secrets.token_hex(16)}"
		self.vapid_private_key = secrets.token_hex(32)
		if not self.is_new():
			self.save()
		return {"public_key": self.vapid_public_key}
