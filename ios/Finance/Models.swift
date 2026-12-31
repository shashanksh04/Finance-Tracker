import Foundation

nonisolated struct Tokens: Codable { let accessToken, refreshToken: String }

nonisolated struct User: Decodable {
    struct Settings: Decodable { let currency: String? }
    let id, email, fullName: String
    let settings: Settings?
    var currency: String { settings?.currency ?? "USD" }
}

nonisolated struct Page<Item: Decodable & Sendable>: Decodable, Sendable {
    let items: [Item]
    let totalPages: Int?
}

nonisolated struct CardStatement: Decodable, Hashable {
    let date, dueDate: String
    let balance, minPayment, amountDue, minDue: Decimal
    let isEntered: Bool
}

nonisolated struct Account: Decodable, Identifiable, Hashable {
    let id, name, type, currency: String
    let balance: Decimal
    let creditLimit: Decimal?
    let statementDay: Int?
    let dueDays: Int
    let minPaymentPercent: Decimal
    let statement: CardStatement?

    static let types = ["checking", "savings", "cash", "credit", "loan", "investment", "other"]
    static func isDebt(_ type: String) -> Bool { type == "credit" || type == "loan" }
    var isDebt: Bool { Account.isDebt(type) }

    static func icon(_ type: String) -> String {
        switch type {
        case "savings": "banknote"
        case "cash": "wallet.pass"
        case "credit": "creditcard"
        case "loan": "building.columns"
        case "investment": "chart.line.uptrend.xyaxis"
        default: "building.columns.fill"
        }
    }
}

nonisolated struct Category: Decodable, Identifiable, Hashable {
    let id, name, type: String
    let icon: String?
}

nonisolated struct Share: Decodable, Hashable {
    let categoryId, categoryName, categoryIcon: String?
    let amount: Decimal
}

nonisolated enum Kind: String, Decodable, CaseIterable, Identifiable {
    case expense, income, transfer
    var id: Self { self }
    var title: String { rawValue.capitalized }
}

nonisolated struct Transaction: Decodable, Identifiable, Hashable {
    let id, accountId, accountName: String
    let toAccountId, toAccountName: String?
    let categoryId, categoryName, categoryIcon: String?
    let amount: Decimal
    let type: Kind
    let description: String
    let merchant, notes: String?
    let date: String
    let splits: [Share]
    var title: String { description.isEmpty ? merchant ?? type.title : description }
}

nonisolated struct Recurring: Decodable, Identifiable, Hashable {
    let id, accountId, accountName: String
    let toAccountId, toAccountName: String?
    let categoryId, categoryName: String?
    let amount: Decimal
    let paysAmountDue: Bool
    let type: Kind
    let description: String
    let merchant: String?
    let frequency: String
    let intervalValue: Int
    let nextDate: String
    let endDate: String?
    let isActive: Bool
    let splits: [Share]
    var title: String { description.isEmpty ? merchant ?? type.title : description }

    static let frequencies = ["daily", "weekly", "biweekly", "monthly", "quarterly", "yearly"]

    /// "Every month", "Every 2 months".
    static func repeats(_ frequency: String, _ interval: Int) -> String {
        let units = ["daily": "day", "weekly": "week", "biweekly": "week", "monthly": "month", "quarterly": "quarter", "yearly": "year"]
        let unit = units[frequency] ?? frequency
        let count = frequency == "biweekly" ? interval * 2 : interval
        return count == 1 ? "Every \(unit)" : "Every \(count) \(unit)s"
    }
}

nonisolated struct Dashboard: Decodable {
    struct Budget: Decodable { let category: String; let period: String?; let budgeted, spent, percentage: Decimal }
    struct Entry: Decodable, Identifiable { let id, description: String; let amount: Decimal; let currency: String?; let type: Kind; let date: String }
    struct Bill: Decodable, Identifiable { let id, name: String; let amount: Decimal; let dueDate: String }
    struct Goal: Decodable, Identifiable { let id, name: String; let progress: Decimal }
    struct Spending: Decodable { let categoryName: String; let categoryIcon: String?; let amount, percentage: Decimal }

    // A server from before these were added leaves out the optional ones.
    let currency: String?
    let otherCurrencies: [String]?
    let totalBalance, monthlyIncome, monthlyExpenses: Decimal
    let budgetHealth: [Budget]
    let recentTransactions: [Entry]
    let upcomingBills: [Bill]
    let goalProgress: [Goal]
    let spendingByCategory: [Spending]
}
