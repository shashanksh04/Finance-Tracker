import SwiftUI

struct RecurringView: View {
    @Environment(AppModel.self) private var model
    @State private var items: [Recurring]?
    @State private var problem: String?
    @State private var failure: String?
    @State private var isAdding = false
    @State private var editing: Recurring?
    @State private var deleting: Recurring?

    var body: some View {
        NavigationStack {
            Loaded(value: items, problem: problem, retry: load) { items in
                List {
                    if let problem { Label(problem, systemImage: "wifi.exclamationmark").foregroundStyle(.secondary) }
                    ForEach(items) { item in
                        Button { editing = item } label: { row(item) }
                            .tint(.primary)
                            .swipeActions {
                                Button("Delete", systemImage: "trash") { deleting = item }.tint(.red)
                                Button(item.isActive ? "Pause" : "Resume", systemImage: item.isActive ? "pause" : "play") {
                                    run { try await model.change("PUT", "/recurring/\(item.id)", ["is_active": !item.isActive]) }
                                }
                                .tint(.orange)
                            }
                    }
                }
                .refreshable { await load() }
                .overlay {
                    if items.isEmpty { ContentUnavailableView("Nothing repeats yet", systemImage: "repeat", description: Text("Add rent, a salary or a card payment.")) }
                }
            }
            .navigationTitle("Recurring")
            .toolbar { Button("Add recurring", systemImage: "plus") { isAdding = true }.disabled(model.accounts.isEmpty) }
            .sheet(isPresented: $isAdding) { RecurringForm(existing: nil) }
            .sheet(item: $editing) { RecurringForm(existing: $0) }
            .confirmationDialog("Stop and delete \(deleting?.title ?? "")?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }), titleVisibility: .visible, presenting: deleting) { item in
                Button("Delete", role: .destructive) { run { try await model.change("DELETE", "/recurring/\(item.id)") } }
            } message: { _ in Text("Transactions it already added stay.") }
            .problemAlert($failure)
        }
        .task(id: model.changes) { await load() }
    }

    private func load() async {
        do {
            if model.accounts.isEmpty { try await model.loadShared() }
            items = try await model.api.get("/recurring/")
            problem = nil
        } catch {
            if let text = loadProblem(error) { problem = text }
        }
    }

    private func run(_ action: @escaping () async throws -> Void) {
        Task { do { try await action() } catch { failure = error.localizedDescription } }
    }

    private func row(_ item: Recurring) -> some View {
        HStack {
            VStack(alignment: .leading) {
                Text(item.title)
                Text(item.type == .transfer ? "\(item.accountName) → \(item.toAccountName ?? "")" : item.accountName)
                    .font(.caption).foregroundStyle(.secondary)
                Text(item.isActive ? "Next: \(Day.label(item.nextDate))" : "Paused")
                    .font(.caption).foregroundStyle(item.isActive ? Color.secondary : .orange)
            }
            Spacer()
            VStack(alignment: .trailing) {
                AmountText(amount: item.amount, kind: item.type, currency: model.currency(of: item.accountId))
                Text((item.paysAmountDue ? "Amount due · " : "") + Recurring.repeats(item.frequency, item.intervalValue))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .contentShape(.rect)
    }
}

struct RecurringForm: View {
    @Environment(AppModel.self) private var model
    let existing: Recurring?
    @State private var kind: Kind
    @State private var amount: String
    @State private var paysDue: Bool
    @State private var details: String
    @State private var merchant: String
    @State private var fromId: String?
    @State private var toId: String?
    @State private var categoryId: String?
    @State private var shares: [ShareInput]
    @State private var frequency: String
    @State private var interval: Int
    @State private var nextDate: Date
    @State private var ends: Bool
    @State private var endDate: Date

    init(existing: Recurring?) {
        self.existing = existing
        let fixed = existing.flatMap { $0.paysAmountDue ? nil : $0.amount }
        _kind = State(initialValue: existing?.type ?? .expense)
        _amount = State(initialValue: fixed?.fieldText ?? "")
        _paysDue = State(initialValue: existing?.paysAmountDue ?? false)
        _details = State(initialValue: existing?.description ?? "")
        _merchant = State(initialValue: existing?.merchant ?? "")
        _fromId = State(initialValue: existing?.accountId)
        _toId = State(initialValue: existing?.toAccountId)
        _categoryId = State(initialValue: existing?.categoryId)
        _shares = State(initialValue: (existing?.splits ?? []).map { ShareInput(categoryId: $0.categoryId, amount: $0.amount.fieldText) })
        _frequency = State(initialValue: existing?.frequency ?? "monthly")
        _interval = State(initialValue: existing?.intervalValue ?? 1)
        _nextDate = State(initialValue: existing.map { Day.date($0.nextDate) } ?? .now)
        _ends = State(initialValue: existing?.endDate != nil)
        _endDate = State(initialValue: existing?.endDate.map { Day.date($0) } ?? .now)
    }

    private var isTransfer: Bool { kind == .transfer }
    private var usesDue: Bool { isTransfer && paysDue }
    private var card: Account? { isTransfer ? model.account(toId).flatMap { $0.type == "credit" ? $0 : nil } : nil }
    private var total: Decimal? { Decimal.typed(amount) }
    private var canSave: Bool {
        guard AccountPickers.isValid(kind, fromId, toId), !ends || Day.text(endDate) >= Day.text(nextDate) else { return false }
        return usesDue || ((total ?? 0) > 0 && (isTransfer || CategorySection.isValid(shares, total: total)))
    }

    var body: some View {
        EditSheet(title: existing == nil ? "New recurring" : "Edit recurring", canSave: canSave, save: save) {
            Section {
                if existing == nil {
                    Picker("Type", selection: $kind) { ForEach(Kind.allCases) { Text($0.title).tag($0) } }
                        .pickerStyle(.segmented)
                        .onChange(of: kind) { (categoryId, shares, paysDue) = (nil, [], false) }
                }
                if usesDue { LabeledContent("Amount", value: "Whatever is due") } else { AmountField(title: "Amount", text: $amount) }
                TextField("Description", text: $details)
            }
            Section {
                AccountPickers(kind: kind, fromId: $fromId, toId: $toId)
                    .onChange(of: toId) { paysDue = false }
                if let card, card.statementDay != nil || paysDue {
                    Toggle("Pay the amount due", isOn: $paysDue).onChange(of: paysDue) { if paysDue { followStatement(card) } }
                }
            } footer: {
                if usesDue {
                    Text("Worked out on the day, less anything already paid. Skipped when nothing is due.")
                } else if let card, card.statementDay == nil {
                    Text("To pay the amount due each month, set this card's statement day in Accounts.")
                }
            }
            if !isTransfer {
                CategorySection(kind: kind, total: total, currency: model.currency(of: fromId), categoryId: $categoryId, shares: $shares)
            }
            Section {
                Picker("Repeats", selection: $frequency) { ForEach(Recurring.frequencies, id: \.self) { Text($0.capitalized).tag($0) } }
                Stepper(Recurring.repeats(frequency, interval), value: $interval, in: 1...365)
                DatePicker("Next date", selection: $nextDate, displayedComponents: .date)
                Toggle("Ends", isOn: $ends)
                if ends { DatePicker("End date", selection: $endDate, in: nextDate..., displayedComponents: .date) }
            }
            if !isTransfer { Section { TextField("Merchant", text: $merchant) } }
        }
        .onAppear { if fromId == nil { fromId = (model.accounts.first { $0.type == "checking" } ?? model.accounts.first)?.id } }
    }

    private func followStatement(_ card: Account) {
        (frequency, interval) = ("monthly", 1)
        if let due = card.statement?.dueDate, Day.daysUntil(due) >= 0 { nextDate = Day.date(due) }
    }

    private func save() async throws {
        let isSplit = !isTransfer && !shares.isEmpty
        var body: JSON = [
            "description": details, "account_id": fromId, "to_account_id": isTransfer ? toId : nil,
            "category_id": isTransfer || isSplit ? nil : categoryId,
            "merchant": isTransfer || merchant.isEmpty ? nil : merchant,
            "pays_amount_due": usesDue, "frequency": frequency, "interval_value": interval,
            "next_date": Day.text(nextDate), "end_date": ends ? Day.text(endDate) : nil,
        ]
        if !usesDue { body["amount"] = total }
        if isSplit { body["splits"] = CategorySection.body(shares) } else if existing?.splits.isEmpty == false { body["splits"] = [Any]() }
        if let existing {
            try await model.change("PUT", "/recurring/\(existing.id)", body)
        } else {
            body["type"] = kind.rawValue
            try await model.change("POST", "/recurring/", body)
        }
    }
}
