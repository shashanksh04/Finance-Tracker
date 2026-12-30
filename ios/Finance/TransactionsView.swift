import SwiftUI

struct TransactionsView: View {
    @Environment(AppModel.self) private var model
    @State private var items: [Transaction]?
    @State private var page = 1
    @State private var totalPages = 1
    @State private var search = ""
    @State private var kind: Kind?
    @State private var problem: String?
    @State private var failure: String?
    @State private var isAdding = false
    @State private var editing: Transaction?
    @State private var deleting: Transaction?

    private struct Query: Equatable { let changes: Int; let search: String; let kind: Kind? }
    private var query: Query { Query(changes: model.changes, search: search, kind: kind) }

    var body: some View {
        NavigationStack {
            Loaded(value: items, problem: problem, retry: { await load(1) }) { list($0) }
                .navigationTitle("Transactions")
                .searchable(text: $search, prompt: "Search")
                .toolbar {
                    ToolbarItem(placement: .topBarLeading) {
                        Menu("Filter", systemImage: kind == nil ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill") {
                            Picker("Show", selection: $kind) {
                                Text("Everything").tag(Kind?.none)
                                ForEach(Kind.allCases) { Text($0.title).tag(Kind?.some($0)) }
                            }
                        }
                    }
                    ToolbarItem(placement: .primaryAction) {
                        Button("Add transaction", systemImage: "plus") { isAdding = true }.disabled(model.accounts.isEmpty)
                    }
                }
                .sheet(isPresented: $isAdding) { TransactionForm(existing: nil) }
                .sheet(item: $editing) { TransactionForm(existing: $0) }
                .confirmationDialog("Delete \(deleting?.title ?? "")?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }), titleVisibility: .visible, presenting: deleting) { item in
                    Button("Delete", role: .destructive) { delete(item) }
                } message: { _ in Text("The account's balance changes back.") }
                .problemAlert($failure)
        }
        .task(id: query) {
            if !search.isEmpty { try? await Task.sleep(for: .milliseconds(300)) }
            if !Task.isCancelled { await load(1) }
        }
    }

    private func load(_ wanted: Int) async {
        var filter = ["page": "\(wanted)", "page_size": "50"]
        if !search.isEmpty { filter["search"] = search }
        if let kind { filter["type"] = kind.rawValue }
        let asked = query
        do {
            if model.accounts.isEmpty { try await model.loadShared() }
            let result: Page<Transaction> = try await model.api.get("/transactions/", filter)
            guard asked == query else { return }
            let known = Set(wanted == 1 ? [] : (items ?? []).map(\.id))
            items = (wanted == 1 ? [] : items ?? []) + result.items.filter { !known.contains($0.id) }
            page = wanted
            totalPages = result.totalPages ?? 1
            problem = nil
        } catch {
            if let text = loadProblem(error) { problem = text }
        }
    }

    private func delete(_ item: Transaction) {
        Task {
            do { try await model.change("DELETE", "/transactions/\(item.id)") } catch { failure = error.localizedDescription }
        }
    }

    private func list(_ items: [Transaction]) -> some View {
        let days = Dictionary(grouping: items, by: \.date)
        return List {
            if let problem { Label(problem, systemImage: "wifi.exclamationmark").foregroundStyle(.secondary) }
            ForEach(days.keys.sorted(by: >), id: \.self) { day in
                Section(Day.label(day)) {
                    ForEach(days[day] ?? []) { item in
                        Button { editing = item } label: { TransactionRow(item: item, currency: model.currency(of: item.accountId)) }
                            .tint(.primary)
                            .swipeActions {
                                Button("Delete", systemImage: "trash") { deleting = item }.tint(.red)
                            }
                    }
                }
            }
            if page < totalPages {
                ProgressView().frame(maxWidth: .infinity).id(page).task { await load(page + 1) }
            }
        }
        .refreshable { await load(1) }
        .overlay {
            if items.isEmpty {
                if search.isEmpty { ContentUnavailableView("No transactions", systemImage: "list.bullet") } else { ContentUnavailableView.search(text: search) }
            }
        }
    }
}

struct TransactionRow: View {
    let item: Transaction
    let currency: String

    private var detail: String {
        if item.type == .transfer { return "\(item.accountName) → \(item.toAccountName ?? "deleted account")" }
        let category = item.splits.isEmpty ? item.categoryName ?? "No category" : item.splits.map { $0.categoryName ?? "No category" }.joined(separator: " + ")
        return "\(category) · \(item.accountName)"
    }
    private var icon: String {
        if item.type == .transfer { return "↔️" }
        return item.splits.isEmpty ? item.categoryIcon ?? "•" : "🧾"
    }

    var body: some View {
        HStack(spacing: 12) {
            Text(icon).font(.title3).frame(width: 30).accessibilityHidden(true)
            VStack(alignment: .leading) {
                Text(item.title).lineLimit(1)
                Text(detail).font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
            Spacer()
            AmountText(amount: item.amount, kind: item.type, currency: currency)
        }
        .contentShape(.rect)
    }
}

/// One category's part of a split, as typed.
struct ShareInput: Identifiable {
    let id = UUID()
    var categoryId: String?
    var amount = ""
}

/// The category, or several with an amount each.
struct CategorySection: View {
    @Environment(AppModel.self) private var model
    let kind: Kind
    let total: Decimal?
    let currency: String
    @Binding var categoryId: String?
    @Binding var shares: [ShareInput]

    static func isValid(_ shares: [ShareInput], total: Decimal?) -> Bool {
        let amounts = shares.map { Decimal.typed($0.amount) ?? 0 }
        return shares.isEmpty || (amounts.allSatisfy { $0 > 0 } && amounts.reduce(0, +) == total)
    }

    static func body(_ shares: [ShareInput]) -> [[String: Any]] {
        shares.map { ["category_id": $0.categoryId.map { $0 as Any } ?? NSNull(), "amount": Decimal.typed($0.amount) ?? 0] }
    }

    var body: some View {
        if shares.isEmpty {
            Section {
                picker("Category", $categoryId)
                Button("Split across categories", systemImage: "square.split.2x1") {
                    shares = [ShareInput(categoryId: categoryId), ShareInput()]
                }
            }
        } else {
            Section {
                ForEach($shares) { $share in
                    HStack {
                        picker("Category", $share.categoryId).labelsHidden()
                        Spacer()
                        TextField("0", text: $share.amount)
                            .keyboardType(.decimalPad).multilineTextAlignment(.trailing).frame(width: 100)
                            .accessibilityLabel("Share amount")
                    }
                }
                .onDelete { shares.remove(atOffsets: $0) }
                Button("Add category", systemImage: "plus") {
                    shares.append(ShareInput(amount: left > 0 ? left.fieldText : ""))
                }
                .disabled(shares.count >= 20)
                Button("Don't split", role: .destructive) {
                    categoryId = shares.first?.categoryId
                    shares = []
                }
            } header: {
                Text("Split")
            } footer: {
                if left != 0 {
                    Text(left > 0 ? "\(left.money(currency)) left to share out" : "\((-left).money(currency)) too much").foregroundStyle(.red)
                }
            }
        }
    }

    private var left: Decimal { (total ?? 0) - shares.reduce(0) { $0 + (Decimal.typed($1.amount) ?? 0) } }

    private func picker(_ title: String, _ selection: Binding<String?>) -> some View {
        Picker(title, selection: selection) {
            Text("No category").tag(String?.none)
            ForEach(model.categories.filter { $0.type == kind.rawValue }) { category in
                Text([category.icon, category.name].compactMap(\.self).joined(separator: " ")).tag(String?.some(category.id))
            }
        }
    }
}

/// From and To for a transfer, or one account otherwise.
struct AccountPickers: View {
    @Environment(AppModel.self) private var model
    let kind: Kind
    @Binding var fromId: String?
    @Binding var toId: String?

    static func isValid(_ kind: Kind, _ fromId: String?, _ toId: String?) -> Bool {
        fromId != nil && (kind != .transfer || (toId != nil && toId != fromId))
    }

    private var destinations: [Account] {
        model.accounts.filter { $0.id != fromId && $0.currency == model.currency(of: fromId) }
    }

    var body: some View {
        Picker(kind == .transfer ? "From" : "Account", selection: $fromId) {
            if fromId == nil { Text("Choose").tag(String?.none) }
            ForEach(model.accounts) { Text($0.name).tag(String?.some($0.id)) }
        }
        .onChange(of: fromId) { if !destinations.contains(where: { $0.id == toId }) { toId = nil } }
        if kind == .transfer {
            Picker("To", selection: $toId) {
                if toId == nil { Text("Choose").tag(String?.none) }
                ForEach(destinations) { Text($0.name).tag(String?.some($0.id)) }
            }
        }
    }
}

struct TransactionForm: View {
    @Environment(AppModel.self) private var model
    let existing: Transaction?
    @State private var kind: Kind
    @State private var amount: String
    @State private var details: String
    @State private var merchant: String
    @State private var notes: String
    @State private var fromId: String?
    @State private var toId: String?
    @State private var categoryId: String?
    @State private var shares: [ShareInput]
    @State private var date: Date

    init(existing: Transaction?) {
        self.existing = existing
        _kind = State(initialValue: existing?.type ?? .expense)
        _amount = State(initialValue: existing?.amount.fieldText ?? "")
        _details = State(initialValue: existing?.description ?? "")
        _merchant = State(initialValue: existing?.merchant ?? "")
        _notes = State(initialValue: existing?.notes ?? "")
        _fromId = State(initialValue: existing?.accountId)
        _toId = State(initialValue: existing?.toAccountId)
        _categoryId = State(initialValue: existing?.categoryId)
        _shares = State(initialValue: (existing?.splits ?? []).map { ShareInput(categoryId: $0.categoryId, amount: $0.amount.fieldText) })
        _date = State(initialValue: existing.map { Day.date($0.date) } ?? .now)
    }

    private var total: Decimal? { Decimal.typed(amount) }
    private var canSave: Bool {
        (total ?? 0) > 0 && AccountPickers.isValid(kind, fromId, toId) && (kind == .transfer || CategorySection.isValid(shares, total: total))
    }

    var body: some View {
        EditSheet(title: existing == nil ? "New transaction" : "Edit transaction", canSave: canSave, save: save) {
            Section {
                Picker("Type", selection: $kind) { ForEach(Kind.allCases) { Text($0.title).tag($0) } }
                    .pickerStyle(.segmented)
                    .onChange(of: kind) { (categoryId, shares) = (nil, []) }
                AmountField(title: "Amount", text: $amount)
                TextField("Description", text: $details)
            }
            Section {
                AccountPickers(kind: kind, fromId: $fromId, toId: $toId)
                DatePicker("Date", selection: $date, displayedComponents: .date)
            }
            if kind != .transfer {
                CategorySection(kind: kind, total: total, currency: model.currency(of: fromId), categoryId: $categoryId, shares: $shares)
            }
            Section {
                if kind != .transfer { TextField("Merchant", text: $merchant) }
                TextField("Notes", text: $notes, axis: .vertical)
            }
        }
        .onAppear { if fromId == nil { fromId = (model.accounts.first { $0.type == "checking" } ?? model.accounts.first)?.id } }
    }

    private func save() async throws {
        let isTransfer = kind == .transfer
        let isSplit = !isTransfer && !shares.isEmpty
        var body: JSON = [
            "type": kind.rawValue, "amount": total, "description": details, "date": Day.text(date),
            "account_id": fromId, "to_account_id": isTransfer ? toId : nil,
            "category_id": isTransfer || isSplit ? nil : categoryId,
            "merchant": isTransfer ? nil : merchant, "notes": notes,
        ]
        if isSplit { body["splits"] = CategorySection.body(shares) } else if existing?.splits.isEmpty == false { body["splits"] = [Any]() }
        if let existing {
            try await model.change("PUT", "/transactions/\(existing.id)", body)
        } else {
            try await model.change("POST", "/transactions/", body)
        }
    }
}
