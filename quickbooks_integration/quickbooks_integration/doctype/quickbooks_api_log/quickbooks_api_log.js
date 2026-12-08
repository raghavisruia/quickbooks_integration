// QuickBooks API Log form: a read-only record of one call, so it has no Save. The request and the
// response are stored as one line of JSON; the form shows them indented. A body that the log cut at
// its size limit is not valid JSON and shows as stored. The endpoint breaks only after a "/".

frappe.ui.form.on("QuickBooks API Log", {
	refresh(frm) {
		// Every field is read-only; a user with all rights (Administrator) would still get a Save.
		frm.disable_save();
		["request", "response", "error"].forEach((fieldname) => show_indented(frm, fieldname));
		show_endpoint(frm);
	},
});

function show_endpoint(frm) {
	const value = frm.doc.endpoint;
	const $value = frm.fields_dict.endpoint && frm.fields_dict.endpoint.$wrapper.find(".control-value");
	if (!value || !$value || !$value.length) return;
	const [scheme, rest] = value.includes("://") ? value.split(/:\/\/(.*)/s) : ["", value];
	const parts = rest.split("/").map((part) => frappe.utils.escape_html(part));
	$value
		.html((scheme ? `${frappe.utils.escape_html(scheme)}://` : "") + parts.join("/<wbr>"))
		.css({ "overflow-wrap": "break-word", "word-break": "normal" });
}

function show_indented(frm, fieldname) {
	const value = frm.doc[fieldname];
	const $pre = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].$wrapper.find(".control-value pre");
	if (!value || !$pre || !$pre.length) return;
	let text = value;
	try {
		text = JSON.stringify(JSON.parse(value), null, 2);
	} catch (e) {
		// Not JSON: show the stored text.
	}
	$pre.text(text).css({ "max-height": "480px", overflow: "auto", "white-space": "pre" });
}
