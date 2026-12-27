abstract interface class NetworkStatus {
  Future<bool> get isConnected;

  Stream<bool> get onConnectivityChanged;
}

class NoNetwork implements NetworkStatus {
  @override
  Future<bool> get isConnected async => false;

  @override
  Stream<bool> get onConnectivityChanged => Stream.value(false);
}
