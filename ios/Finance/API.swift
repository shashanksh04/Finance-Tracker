import Foundation
import Security

struct APIError: LocalizedError {
    let status: Int
    let message: String
    var errorDescription: String? { message }
}

typealias JSON = [String: Any?]

/// Talks to the user's own Finance Tracker server.
final class API {
    let server: String
    private(set) var tokens: Tokens?
    var onSignedOut: () -> Void = {}
    private var refreshing: Task<Void, Error>?

    private static let session: URLSession = {
        // Nothing financial is left in the cache folder.
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 20
        return URLSession(configuration: config)
    }()

    init(server: String, tokens: Tokens? = nil) {
        self.server = server
        self.tokens = tokens
    }

    /// Turns what the user typed into an address, assuming https.
    static func address(_ typed: String) -> String? {
        var text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.contains("://") { text = "https://" + text }
        while text.hasSuffix("/") { text.removeLast() }
        if text.hasSuffix("/api") { text.removeLast(4) }
        guard let url = URL(string: text), ["http", "https"].contains(url.scheme), url.host()?.isEmpty == false else { return nil }
        return text
    }

    func authenticate(_ path: String, _ body: JSON) async throws {
        save(try decode(try await send("POST", path, body: body, signed: false)))
    }

    func get<T: Decodable>(_ path: String, _ query: [String: String] = [:]) async throws -> T {
        try decode(try await signedSend("GET", path, query: query))
    }

    func send(_ method: String, _ path: String, _ body: JSON? = nil) async throws {
        _ = try await signedSend(method, path, body: body)
    }

    func signOut() async {
        if let tokens { _ = try? await send("POST", "/auth/logout", body: ["refresh_token": tokens.refreshToken], signed: true) }
        forget()
    }

    private func forget() {
        tokens = nil
        Keychain.save(nil)
        onSignedOut()
    }

    private func save(_ new: Tokens) {
        tokens = new
        Keychain.save(new)
    }

    private func signedSend(_ method: String, _ path: String, query: [String: String] = [:], body: JSON? = nil) async throws -> Data {
        let used = tokens?.accessToken
        do {
            return try await send(method, path, query: query, body: body, signed: true)
        } catch let error as APIError where error.status == 401 {
            // Another request may already have renewed it.
            if tokens?.accessToken == used { try await refresh() }
            return try await send(method, path, query: query, body: body, signed: true)
        }
    }

    /// One renewal at a time: each refresh token works only once. It runs in its
    /// own task so that leaving a screen can't cancel it and lose the new tokens.
    private func refresh() async throws {
        if let refreshing { return try await refreshing.value }
        let task = Task {
            defer { refreshing = nil }
            guard let tokens else { throw APIError(status: 401, message: "Please sign in again.") }
            do {
                save(try decode(try await send("POST", "/auth/refresh", body: ["refresh_token": tokens.refreshToken], signed: false)))
            } catch let error as APIError where error.status == 401 {
                forget()
                throw APIError(status: 401, message: "Please sign in again.")
            }
        }
        refreshing = task
        try await task.value
    }

    private func send(_ method: String, _ path: String, query: [String: String] = [:], body: JSON? = nil, signed: Bool) async throws -> Data {
        guard var parts = URLComponents(string: server + "/api" + path) else { throw APIError(status: 0, message: "That server address isn't valid.") }
        if !query.isEmpty {
            parts.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
            // URLComponents leaves "+" alone, but servers read it as a space.
            parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        }
        var request = URLRequest(url: parts.url!)
        request.httpMethod = method
        if signed, let tokens { request.setValue("Bearer \(tokens.accessToken)", forHTTPHeaderField: "Authorization") }
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body.mapValues { $0 ?? NSNull() })
        }
        let (data, response) = try await Self.session.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else { throw APIError(status: status, message: Self.message(data, status)) }
        return data
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIError(status: 0, message: "The server sent something this app can't read. Check the address, and that the server is up to date.")
        }
    }

    private static func message(_ data: Data, _ status: Int) -> String {
        let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"]
        if let text = detail as? String { return text }
        if let list = detail as? [[String: Any]] {
            let texts = list.compactMap { ($0["msg"] as? String)?.replacingOccurrences(of: "Value error, ", with: "") }
            if !texts.isEmpty { return texts.joined(separator: "\n") }
        }
        return status == 429 ? "Too many tries. Wait a minute, then try again." : "The server had a problem (\(status))."
    }
}

/// The sign-in, kept on this device only and never backed up.
enum Keychain {
    private static let query: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "finance-tracker",
        kSecAttrAccount as String: "tokens",
    ]

    static func save(_ tokens: Tokens?) {
        SecItemDelete(query as CFDictionary)
        guard let tokens, let data = try? JSONEncoder().encode(tokens) else { return }
        var item = query
        item[kSecValueData as String] = data
        item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        SecItemAdd(item as CFDictionary, nil)
    }

    static func load() -> Tokens? {
        var item = query
        item[kSecReturnData as String] = true
        var result: AnyObject?
        guard SecItemCopyMatching(item as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(Tokens.self, from: data)
    }
}
