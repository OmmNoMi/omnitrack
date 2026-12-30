from frappe.model.document import Document

from omnitrack.api.virtual_room import clean_link_rows
from omnitrack.utils.optional_links import OptionalLinks

class OmniTrackWorkspace(OptionalLinks, Document):
	def validate(self):
		clean_link_rows(self, "meeting_lines", "join_url")
